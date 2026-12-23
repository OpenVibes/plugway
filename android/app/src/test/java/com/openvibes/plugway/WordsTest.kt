package com.openvibes.plugway

import com.openvibes.plugway.data.App
import com.openvibes.plugway.data.tidyAddress
import com.openvibes.plugway.logic.Setup
import com.openvibes.plugway.logic.Words
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneOffset

class WordsTest {
    private val now = Instant.parse("2026-12-23T12:00:00Z")
    private val zone = ZoneOffset.UTC
    private fun app(state: String) = App(slug = "weather", name = "Weather", state = state)

    @Test fun numbers() {
        assertEquals("127,597", Words.num(127597))
        assertEquals("1 app", Words.plural(1, "app"))
        assertEquals("2 apps", Words.plural(2, "app"))
        assertEquals("850 ms", Words.ms(850))
        assertEquals("2.5 s", Words.ms(2500))
        assertEquals("999", Words.size(999))
        assertEquals("1.5k", Words.size(1500))
        assertEquals("12k", Words.size(12400))
        assertEquals(3, Words.words("  one two\nthree "))
        assertEquals(2, Words.tokens("seven ch"))
    }

    @Test fun times() {
        assertEquals("09:05", Words.clock("2026-12-23T09:05:00Z", now, zone))
        assertEquals("3 Dec, 14:05", Words.clock("2026-12-03T14:05:00Z", now, zone))
        assertEquals("", Words.clock(null, now, zone))
        assertEquals("never", Words.ago(null, now))
        assertEquals("just now", Words.ago("2026-12-23T11:59:30Z", now))
        assertEquals("5 min ago", Words.ago("2026-12-23T11:55:00Z", now))
        assertEquals("3 h ago", Words.ago("2026-12-23T09:00:00Z", now))
        assertEquals("2 days ago", Words.ago("2026-12-21T12:00:00Z", now))
        assertEquals("under a minute", Words.until("2026-12-23T12:00:30Z", now))
        assertEquals("14 min", Words.until("2026-12-23T12:14:00Z", now))
        assertEquals("2 h", Words.until("2026-12-23T13:55:00Z", now))
    }

    @Test fun whatAnAppSays() {
        assertEquals("Stays on", Words.state(app("on").copy(held = true), now))
        assertEquals("Sleeps in 14 min", Words.state(app("on").copy(sleepsAt = "2026-12-23T12:14:00Z"), now))
        assertEquals("Asleep", Words.state(app("asleep"), now))
        assertEquals("Waking up. This usually takes 2.0 s.", Words.sentence(app("waking").copy(wakeMs = 2000), now, zone))
        assertEquals("Asleep since 09:00. It wakes when an agent calls it.",
            Words.sentence(app("asleep").copy(stateSince = "2026-12-23T09:00:00Z"), now, zone))
        assertEquals("Off. Its server is stopped, and no agent can wake it.", Words.sentence(app("off"), now, zone))
        assertEquals("Hidden from agents. Its server is left as it is.", Words.sentence(app("disconnected"), now, zone))
        assertEquals("Hidden from agents.", Words.sentence(app("disconnected").copy(transport = "stdio"), now, zone))
        assertTrue(Words.isGiven(app("down")) && Words.isGiven(app("asleep")) && !Words.isGiven(app("off")) && !Words.isGiven(app("disconnected")))
    }

    @Test fun theSentenceAboveTheSockets() {
        assertEquals("10 apps, none awake. Your agents start with 899 tokens instead of 4,632.", Words.board(10, 0, 899, 4632))
        assertEquals("1 app, 1 awake.", Words.board(1, 1, 500, 100))
    }

    @Test fun addresses() {
        assertEquals("http://my-server:8641", tidyAddress(" my-server:8641/ "))
        assertEquals("http://100.64.0.1:8641", tidyAddress("100.64.0.1:8641/mcp"))
        assertEquals("https://my-server", tidyAddress("https://my-server/app/"))
        assertNull(tidyAddress(""))
        assertNull(tidyAddress("my server"))
        assertNull(tidyAddress("ftp://my-server"))
    }

    @Test fun setupTextsCarryTheAddressAndTheKey() {
        for (agent in Setup.agents) {
            val text = agent.text("http://my-server:8641/mcp", "pwk_sample")
            assertTrue(agent.id, text.contains("http://my-server:8641/mcp") && text.contains("pwk_sample"))
        }
    }
}
