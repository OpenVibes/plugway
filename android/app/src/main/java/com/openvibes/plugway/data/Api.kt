package com.openvibes.plugway.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.add
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.put
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume

/** [status] 0 means no answer at all. */
class ApiError(val status: Int, message: String) : IOException(message) {
    val signedOut get() = status == 401
}

const val UNREACHABLE = "Can't reach the server. Is Tailscale on?"

/** What was typed, made into the server's address. Null when it can't be one. */
fun tidyAddress(typed: String): String? {
    var text = typed.trim().trimEnd('/')
    if (text.isEmpty() || text.any { it.isWhitespace() }) return null
    if (!text.contains("://")) text = "http://$text"
    text = text.removeSuffix("/mcp").removeSuffix("/app").trimEnd('/')
    return text.takeIf { it.toHttpUrlOrNull() != null }
}

/** Plugway's REST API (`/api/v1`). Every call reads the network on Dispatchers.IO. */
class Api(val base: String, private val token: String?) {

    // ---- account
    suspend fun authState(): AuthState = get("/auth/state")
    suspend fun login(email: String, password: String, device: String): Session =
        post("/auth/login") { put("email", email); put("password", password); put("device", device) }

    suspend fun logout() { post<JsonObject>("/auth/logout") }

    // ---- apps
    suspend fun apps(): Apps = get("/apps")
    suspend fun app(slug: String): AppDetail = get("/apps/$slug")
    suspend fun catalog(): Catalog = get("/catalog")
    suspend fun testApp(body: JsonObject): Tested = send("POST", "/apps/test", body, slow)
    suspend fun addApp(body: JsonObject): OneApp = send("POST", "/apps", body, slow)
    suspend fun changeApp(slug: String, body: JsonObjectBuilder.() -> Unit): OneApp = patch("/apps/$slug", body)
    suspend fun connect(slug: String, on: Boolean): OneApp = post("/apps/$slug/${if (on) "connect" else "disconnect"}")
    suspend fun power(slug: String, on: Boolean, confirm: Boolean): OneApp =
        post("/apps/$slug/power") { put("on", on); if (confirm) put("confirm", true) }

    // ---- tools, profiles, instructions, sets
    suspend fun tools(profile: Int, app: String): Tools = get("/tools?profile=$profile&app=${enc(app)}")
    suspend fun setPolicy(profile: Int, ref: String, policy: String?) {
        send<JsonObject>("PUT", "/profiles/$profile/policies", buildJsonObject {
            put("policies", buildJsonArray { add(buildJsonObject { put("ref", ref); put("policy", JsonPrimitive(policy)) }) })
        })
    }

    suspend fun profiles(): Profiles = get("/profiles")
    suspend fun changeProfile(id: Int, body: JsonObjectBuilder.() -> Unit) { patch<JsonObject>("/profiles/$id", body) }
    suspend fun instructions(): Instructions = get("/instructions")
    suspend fun saveInstructions(text: String): Instructions = send("PUT", "/instructions", buildJsonObject { put("text", text) })

    suspend fun sets(): TaskSets = get("/sets")
    suspend fun saveSet(id: Int?, name: String, apps: List<String>): OneSet {
        val body = buildJsonObject {
            put("name", name)
            put("apps", buildJsonArray { apps.forEach { add(it) } })
        }
        return if (id == null) send("POST", "/sets", body) else send("PATCH", "/sets/$id", body)
    }

    suspend fun deleteSet(id: Int) { send<JsonObject>("DELETE", "/sets/$id") }
    suspend fun switchSet(id: Int, on: Boolean): OneSet = post("/sets/$id/switch") { put("on", on) }

    // ---- approvals, calls, activity, feed
    suspend fun approvals(all: Boolean, before: Int? = null): Approvals =
        get("/approvals?status=${if (all) "all" else "pending"}&limit=50" + (before?.let { "&before=$it" } ?: ""))

    suspend fun answer(id: Int, decision: String): Answered = post("/approvals/$id") { put("decision", decision) }
    suspend fun calls(app: String = "", status: String = "", before: Int? = null, limit: Int = 50): Calls =
        get("/calls?limit=$limit&app=${enc(app)}&status=$status" + (before?.let { "&before=$it" } ?: ""))

    suspend fun call(id: Int): OneCall = get("/calls/$id")
    suspend fun usage(days: Int): Usage = get("/usage?days=$days")
    suspend fun activity(before: Int? = null): ActivityPage = get("/activity?limit=50" + (before?.let { "&before=$it" } ?: ""))
    suspend fun undo(id: Int) { post<JsonObject>("/activity/$id/undo") }
    suspend fun feed(since: String?): Feed = get("/feed" + (since?.let { "?since=${enc(it)}" } ?: ""))

    // ---- keys
    suspend fun keys(): Keys = get("/keys")
    suspend fun makeKey(name: String, scope: String, profile: Int?): NewKey =
        post("/keys") { put("name", name); put("scope", scope); profile?.let { put("profile_id", it) } }

    suspend fun revokeKey(id: Int) { send<JsonObject>("DELETE", "/keys/$id") }

    /** Reads `/events` until the connection ends or the caller is cancelled. */
    suspend fun events(onOpen: () -> Unit, onEvent: (String) -> Unit) = withContext(Dispatchers.IO) {
        val call = stream.newCall(request("GET", "/events", null))
        // A blocked read only ends when the call is cancelled, so cancellation has to reach the call.
        val watch = launch(Dispatchers.Default) {
            try {
                awaitCancellation()
            } finally {
                call.cancel()
            }
        }
        try {
            call.execute().use { response ->
                if (!response.isSuccessful) throw ApiError(response.code, "No live updates.")
                onOpen()
                val source = response.body?.source() ?: return@use
                while (true) {
                    val line = source.readUtf8Line() ?: break
                    if (line.startsWith("event:")) onEvent(line.substringAfter(':').trim())
                }
            }
        } catch (e: IOException) {
            ensureActive()
            throw e
        } finally {
            watch.cancel()
        }
    }

    // ---- plumbing
    private suspend inline fun <reified T> get(path: String): T = send("GET", path)
    private suspend inline fun <reified T> post(path: String, body: JsonObjectBuilder.() -> Unit = {}): T =
        send("POST", path, buildJsonObject(body))

    private suspend inline fun <reified T> patch(path: String, body: JsonObjectBuilder.() -> Unit): T =
        send("PATCH", path, buildJsonObject(body))

    private suspend inline fun <reified T> send(method: String, path: String, body: JsonObject? = null, client: OkHttpClient = plain): T {
        val text = fetch(method, path, body, client)
        return try {
            PlugJson.decodeFromString<T>(text)
        } catch (e: SerializationException) {
            throw ApiError(-1, "That server answered with something this app can't read.")
        }
    }

    private fun request(method: String, path: String, body: JsonObject?): Request {
        val url = "$base/api/v1$path".toHttpUrlOrNull() ?: throw ApiError(0, "That isn't a server address.")
        val payload = body?.toString()?.toRequestBody(JSON_TYPE)
            ?: if (method == "POST" || method == "PUT" || method == "PATCH") "{}".toRequestBody(JSON_TYPE) else null
        return Request.Builder().url(url).method(method, payload)
            .apply { if (token != null) header("Authorization", "Bearer $token") }
            .build()
    }

    @PublishedApi
    internal suspend fun fetch(method: String, path: String, body: JsonObject?, client: OkHttpClient): String = withContext(Dispatchers.IO) {
        val call = client.newCall(request(method, path, body))
        val answer: Result<Pair<Int, String>> = suspendCancellableCoroutine { waiting ->
            waiting.invokeOnCancellation { call.cancel() }
            waiting.resume(runCatching { call.execute().use { it.code to (it.body?.string() ?: "") } })
        }
        val (code, text) = answer.getOrElse { throw ApiError(0, UNREACHABLE) }
        if (code !in 200..299) throw ApiError(code, problem(code, text))
        text
    }

    companion object {
        private val JSON_TYPE = "application/json".toMediaType()
        private val plain = OkHttpClient.Builder()
            .connectTimeout(6, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).callTimeout(40, TimeUnit.SECONDS)
            .build()

        /** Reading an app before it is plugged in takes as long as the app takes. */
        private val slow = plain.newBuilder().readTimeout(90, TimeUnit.SECONDS).callTimeout(100, TimeUnit.SECONDS).build()

        /** The server sends a line every 20 s; silence for longer means the connection is gone. */
        private val stream = plain.newBuilder().readTimeout(50, TimeUnit.SECONDS).callTimeout(0, TimeUnit.SECONDS).build()

        private fun enc(text: String): String = URLEncoder.encode(text, "UTF-8")

        fun problem(code: Int, body: String): String {
            val detail = runCatching { PlugJson.decodeFromString<Problem>(body).detail as? JsonPrimitive }.getOrNull()?.contentOrNull
            return detail ?: "The server answered $code."
        }
    }
}
