package com.openvibes.plugway.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** Every shape the server sends (CONTRACT.md). Unknown fields are ignored, so the server can add some. */
val PlugJson = Json { ignoreUnknownKeys = true; coerceInputValues = true; explicitNulls = false }

@Serializable data class Health(val app: String = "", val version: String = "", val ok: Boolean = false)

@Serializable data class AuthState(
    @SerialName("needs_owner") val needsOwner: Boolean = false,
    @SerialName("registration_open") val registrationOpen: Boolean = false,
    val version: String = "",
)

@Serializable data class User(val id: Int = 0, val email: String = "", val name: String = "", val role: String = "")
@Serializable data class Session(val token: String, val user: User)

@Serializable data class Power(val kind: String = "none", val unit: String? = null, val can: Boolean = false)

@Serializable data class App(
    val id: Int = 0,
    val slug: String,
    val name: String,
    val about: String = "",
    val color: String = "",
    val transport: String = "http",
    val url: String = "",
    val auth: String = "none",
    @SerialName("header_name") val headerName: String = "",
    @SerialName("has_key") val hasKey: Boolean = false,
    @SerialName("key_tail") val keyTail: String = "",
    val command: String = "",
    val args: List<String> = emptyList(),
    val state: String = "off",
    @SerialName("state_since") val stateSince: String? = null,
    val error: String? = null,
    val mode: String = "always",
    @SerialName("wake_rule") val wakeRule: String = "auto",
    @SerialName("idle_minutes") val idleMinutes: Int = 15,
    val held: Boolean = false,
    @SerialName("sleeps_at") val sleepsAt: String? = null,
    @SerialName("wake_ms") val wakeMs: Int? = null,
    val power: Power = Power(),
    @SerialName("outside_use") val outsideUse: Boolean = false,
    @SerialName("outside_note") val outsideNote: String = "",
    val note: String = "",
    val tools: Int = 0,
    @SerialName("tokens_direct") val tokensDirect: Int = 0,
    @SerialName("calls_24h") val calls24h: Int = 0,
)

@Serializable data class Totals(
    val apps: Int = 0, val on: Int = 0, val asleep: Int = 0, val off: Int = 0, val down: Int = 0, val disconnected: Int = 0,
    val tools: Int = 0,
    @SerialName("tokens_direct") val tokensDirect: Int = 0,
    @SerialName("tokens_through") val tokensThrough: Int = 0,
)

@Serializable data class Apps(val apps: List<App> = emptyList(), val totals: Totals = Totals())
@Serializable data class OneApp(val app: App)

@Serializable data class Tool(
    val app: String = "",
    val name: String,
    val ref: String,
    val description: String = "",
    val kind: String = "write",
    val tokens: Int = 0,
    val policy: String = "allow",
    @SerialName("policy_from") val policyFrom: String = "default",
    val pinned: Boolean = false,
    @SerialName("calls_30d") val calls30d: Int = 0,
)

@Serializable data class AppDetail(val app: App, val guide: String = "", val tools: List<Tool> = emptyList())
@Serializable data class Tools(val tools: List<Tool> = emptyList(), val total: Int = 0)

@Serializable data class Tested(
    val server: String = "", val tools: Int = 0, @SerialName("tokens_direct") val tokensDirect: Int = 0, val about: String = "",
)

@Serializable data class CatalogApp(
    val slug: String, val name: String, val about: String = "", val color: String = "", val url: String = "",
    @SerialName("key_prefix") val keyPrefix: String = "", @SerialName("key_where") val keyWhere: String = "",
    val found: Boolean = false, val plugged: Boolean = false,
)

@Serializable data class Catalog(val apps: List<CatalogApp> = emptyList())

@Serializable data class Ref(val id: Int = 0, val name: String = "")
@Serializable data class AppRef(val slug: String = "", val name: String = "", val color: String = "")

@Serializable data class Approval(
    val id: Int,
    val kind: String = "tool",
    val status: String = "pending",
    val app: AppRef = AppRef(),
    val tool: String? = null,
    val args: String = "",
    val reason: String = "",
    val agent: String = "",
    val key: Ref? = null,
    val profile: Ref? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("expires_at") val expiresAt: String? = null,
    @SerialName("decided_at") val decidedAt: String? = null,
    @SerialName("decided_by") val decidedBy: String? = null,
    val decision: String? = null,
)

@Serializable data class Approvals(val approvals: List<Approval> = emptyList(), val pending: Int = 0)
@Serializable data class Answered(val approval: Approval)

@Serializable data class Call(
    val id: Int,
    val at: String = "",
    val agent: String = "",
    val key: Ref? = null,
    val app: String = "",
    val tool: String = "",
    val ref: String = "",
    /** A short line in the list, the arguments in full for one call. */
    val args: JsonElement = JsonPrimitive(""),
    val ms: Int = 0,
    val chars: Int = 0,
    val status: String = "ok",
    val message: String? = null,
    val note: String? = null,
) {
    val argsLine: String get() = (args as? JsonPrimitive)?.contentOrNull ?: (args as? JsonObject)?.let { if (it.isEmpty()) "" else it.toString() } ?: args.toString()
}

@Serializable data class Calls(val calls: List<Call> = emptyList(), @SerialName("next_before") val nextBefore: Int? = null)
@Serializable data class OneCall(val call: Call)

@Serializable data class UsageDay(val date: String = "", val calls: Int = 0, val errors: Int = 0)
@Serializable data class UsageTool(val ref: String = "", val calls: Int = 0, val errors: Int = 0, @SerialName("avg_ms") val avgMs: Int = 0)
@Serializable data class Never(val ref: String = "", val tokens: Int = 0)
@Serializable data class Failing(val ref: String = "", val errors: Int = 0, @SerialName("last_error") val lastError: String = "")
@Serializable data class AgentCalls(val name: String = "", val calls: Int = 0)

@Serializable data class Usage(
    val days: List<UsageDay> = emptyList(),
    val tools: List<UsageTool> = emptyList(),
    val never: List<Never> = emptyList(),
    val failing: List<Failing> = emptyList(),
    val agents: List<AgentCalls> = emptyList(),
    @SerialName("saved_tokens") val savedTokens: Int = 0,
    val sessions: Int = 0,
)

@Serializable data class Change(
    val id: Int, val at: String = "", val who: String = "", val via: String = "", val text: String = "",
    val app: String? = null, val undoable: Boolean = false, val undone: Boolean = false,
)

@Serializable data class ActivityPage(val items: List<Change> = emptyList(), @SerialName("next_before") val nextBefore: Int? = null)

@Serializable data class FeedEvent(
    val id: Int, val at: String = "", val kind: String = "", val title: String = "", val text: String = "",
    val approval: Approval? = null, val app: String? = null,
)

@Serializable data class Feed(val cursor: String = "0", val pending: Int = 0, val events: List<FeedEvent> = emptyList())

@Serializable data class Key(
    val id: Int,
    val name: String = "",
    val scope: String = "agent",
    @SerialName("profile_id") val profileId: Int = 0,
    @SerialName("profile_name") val profileName: String = "",
    val prefix: String = "",
    @SerialName("last_used_at") val lastUsedAt: String? = null,
    @SerialName("last_agent") val lastAgent: String? = null,
    @SerialName("calls_24h") val calls24h: Int = 0,
)

@Serializable data class Keys(val keys: List<Key> = emptyList())
@Serializable data class NewKey(val key: Key, val token: String)

@Serializable data class Cost(val instructions: Int = 0, val tools: Int = 0, val total: Int = 0, val direct: Int = 0)

@Serializable data class Profile(
    val id: Int,
    val name: String = "",
    @SerialName("is_default") val isDefault: Boolean = false,
    val mode: String = "compact",
    /** "all" or a list of slugs. */
    val apps: JsonElement = JsonPrimitive("all"),
    @SerialName("read_only") val readOnly: Boolean = false,
    val keys: Int = 0,
    val tokens: Cost = Cost(),
) {
    val appList: List<String>? get() = (apps as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }
}

@Serializable data class Profiles(val profiles: List<Profile> = emptyList())

@Serializable data class Instructions(
    val text: String = "", val words: Int = 0, val tokens: Int = 0,
    @SerialName("limit_words") val limitWords: Int = 400, @SerialName("updated_at") val updatedAt: String? = null,
)

@Serializable data class TaskSet(
    val id: Int,
    val name: String = "",
    val apps: List<String> = emptyList(),
    val on: Boolean = false,
    @SerialName("on_since") val onSince: String? = null,
    @SerialName("idle_minutes") val idleMinutes: Int = 120,
    @SerialName("ends_at") val endsAt: String? = null,
)

@Serializable data class TaskSets(val sets: List<TaskSet> = emptyList())
@Serializable data class OneSet(val set: TaskSet)

@Serializable data class Problem(val detail: JsonElement? = null)
