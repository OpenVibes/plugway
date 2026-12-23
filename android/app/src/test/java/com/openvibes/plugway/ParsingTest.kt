package com.openvibes.plugway

import com.openvibes.plugway.data.ActivityPage
import com.openvibes.plugway.data.Api
import com.openvibes.plugway.data.AppDetail
import com.openvibes.plugway.data.Approvals
import com.openvibes.plugway.data.Apps
import com.openvibes.plugway.data.AuthState
import com.openvibes.plugway.data.Call
import com.openvibes.plugway.data.Calls
import com.openvibes.plugway.data.Catalog
import com.openvibes.plugway.data.Feed
import com.openvibes.plugway.data.Health
import com.openvibes.plugway.data.Instructions
import com.openvibes.plugway.data.Keys
import com.openvibes.plugway.data.NewKey
import com.openvibes.plugway.data.OneCall
import com.openvibes.plugway.data.PlugJson
import com.openvibes.plugway.data.Profiles
import com.openvibes.plugway.data.Session
import com.openvibes.plugway.data.TaskSets
import com.openvibes.plugway.data.Tools
import com.openvibes.plugway.data.Usage
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The samples are answers of a real `plugway demo` server. */
class ParsingTest {
    private inline fun <reified T> sample(name: String): T {
        val text = javaClass.classLoader!!.getResource("samples/$name.json")!!.readText()
        return PlugJson.decodeFromString<T>(text)
    }

    @Test fun account() {
        assertEquals("plugway", sample<Health>("health").app)
        assertEquals(false, sample<AuthState>("auth_state").needsOwner)
        val session = sample<Session>("login")
        assertEquals("pws_sample", session.token)
        assertEquals("owner", session.user.role)
    }

    @Test fun appsAndTotals() {
        val apps = sample<Apps>("apps")
        assertEquals(apps.totals.apps, apps.apps.size)
        assertTrue(apps.totals.tokensThrough < apps.totals.tokensDirect)
        val garden = apps.apps.first { it.slug == "garden" }
        assertEquals("on_demand", garden.mode)
        assertEquals("stdio", garden.transport)
        assertTrue(apps.apps.all { it.color.startsWith("#") && it.tools > 0 })
    }

    @Test fun oneAppWithItsTools() {
        val detail = sample<AppDetail>("app")
        assertEquals("workbench", detail.app.slug)
        assertEquals(detail.app.tools, detail.tools.size)
        assertTrue(detail.guide.isNotBlank())
        assertTrue(detail.tools.all { it.ref.startsWith("workbench.") && it.kind in setOf("read", "write", "danger") })
        assertTrue(sample<Tools>("tools").tools.isNotEmpty())
    }

    @Test fun catalogue() {
        assertTrue(sample<Catalog>("catalog").apps.any { it.slug == "paperloft" && it.url.endsWith("/mcp") })
    }

    @Test fun approvals() {
        val answer = sample<Approvals>("approvals")
        val waiting = answer.approvals.filter { it.status == "pending" }
        assertEquals(answer.pending, waiting.size)
        assertEquals("cancel_trip", waiting.first().tool)
        assertEquals("trips", waiting.first().app.slug)
        assertTrue(waiting.first().args.contains("Weekend"))
        assertNull(waiting.first().decidedAt)
    }

    @Test fun calls() {
        val calls = sample<Calls>("calls")
        assertEquals(40, calls.calls.size)
        assertTrue(calls.nextBefore != null)
        val full = sample<OneCall>("call").call
        // The list sends the arguments as a short line, one call sends them in full.
        assertEquals(calls.calls.first().id, full.id)
        assertTrue(full.args is JsonObject)
        assertEquals("", Call(1, args = JsonObject(emptyMap())).argsLine)
        assertEquals("{\"trip\":\"Ghent\"}", Call(1, args = JsonObject(mapOf("trip" to JsonPrimitive("Ghent")))).argsLine)
    }

    @Test fun usageActivityInstructions() {
        val usage = sample<Usage>("usage")
        assertEquals(7, usage.days.size)
        assertTrue(usage.savedTokens > 0 && usage.never.isNotEmpty() && usage.agents.isNotEmpty())
        assertTrue(sample<ActivityPage>("activity").items.any { it.undoable })
        val instructions = sample<Instructions>("instructions")
        assertEquals(400, instructions.limitWords)
        assertTrue(instructions.words > 0)
    }

    @Test fun keysAndProfiles() {
        assertTrue(sample<Keys>("keys").keys.all { it.prefix.startsWith("pwk_") })
        assertEquals("pwk_sample", sample<NewKey>("key_made").token)
        val profiles = sample<Profiles>("profiles").profiles
        assertTrue(profiles.first().isDefault)
        assertNull(profiles.first().appList)
        assertTrue(profiles.first().tokens.total > 0)
    }

    @Test fun feed() {
        assertTrue(sample<Feed>("feed_first").events.isEmpty())
        val feed = sample<Feed>("feed")
        assertEquals("8", feed.cursor)
        assertEquals(2, feed.pending)
        assertTrue(feed.events.filter { it.kind == "approval" || it.kind == "answered" }.all { it.approval != null })
    }

    @Test fun taskSets() {
        val sets = sample<TaskSets>("sets").sets
        assertTrue(sets.isNotEmpty())
        assertTrue(sets.all { it.name.isNotBlank() && it.apps.isNotEmpty() })
    }

    @Test fun aProfileWithItsOwnApps() {
        val one = PlugJson.decodeFromString<Profiles>("""{"profiles":[{"id":2,"name":"Work","apps":["ledger","trips"],"later":1}]}""")
        assertEquals(listOf("ledger", "trips"), one.profiles.single().appList)
    }

    @Test fun errors() {
        val body = javaClass.classLoader!!.getResource("samples/error.json")!!.readText()
        assertEquals("Wrong email or password.", Api.problem(401, body))
        assertEquals("The server answered 502.", Api.problem(502, "<html>"))
        assertEquals("The server answered 422.", Api.problem(422, """{"detail":[{"msg":"no"}]}"""))
    }
}
