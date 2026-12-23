package com.openvibes.plugway

import com.openvibes.plugway.data.Approval
import com.openvibes.plugway.data.Feed
import com.openvibes.plugway.data.FeedEvent
import com.openvibes.plugway.logic.FeedLogic
import com.openvibes.plugway.logic.FeedMemory
import com.openvibes.plugway.logic.Notice
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class FeedLogicTest {
    private fun asks(id: Int, approval: Int, status: String = "pending") =
        FeedEvent(id, kind = "approval", title = "Trips", text = "Cancel a trip?", approval = Approval(approval, status = status))

    private fun answered(id: Int, approval: Int) = FeedEvent(id, kind = "answered", approval = Approval(approval, status = "allowed"))

    @Test fun theFirstReadIsSilent() {
        val (memory, notices) = FeedLogic.step(FeedMemory(), Feed("8", 1, listOf(asks(8, 1))))
        assertEquals(emptyList<Notice>(), notices)
        assertEquals(FeedMemory("8", listOf(8)), memory)
    }

    @Test fun nothingNotifiesTwice() {
        val feed = Feed("9", 1, listOf(asks(9, 2)))
        val (memory, first) = FeedLogic.step(FeedMemory("8"), feed)
        assertEquals(2, (first.single() as Notice.Ask).approval.id)
        assertEquals(emptyList<Notice>(), FeedLogic.step(memory, feed).second)
    }

    @Test fun answeredElsewhereTakesTheNotificationAway() {
        val memory = FeedLogic.step(FeedMemory("8"), Feed("9", 1, listOf(asks(9, 2)))).first
        val notices = FeedLogic.step(memory, Feed("10", 0, listOf(answered(10, 2)))).second
        assertEquals(listOf(Notice.Answered(2), Notice.NothingWaits), notices)
    }

    @Test fun answeredBeforeThePhoneHeardNeverAsks() {
        val both = Feed("10", 0, listOf(asks(9, 2), answered(10, 2)))
        val notices = FeedLogic.step(FeedMemory("8"), both).second
        assertTrue(notices.none { it is Notice.Ask })
    }

    @Test fun aQuestionThatIsNoLongerPendingNeverAsks() {
        assertEquals(emptyList<Notice>(), FeedLogic.step(FeedMemory("8"), Feed("9", 1, listOf(asks(9, 2, "expired")))).second)
    }

    @Test fun downAndBack() {
        val events = listOf(
            FeedEvent(9, kind = "down", title = "Photos is down", text = "It doesn't answer.", app = "photos"),
            FeedEvent(10, kind = "back", title = "Photos is back", text = "", app = "photos"),
        )
        val notices = FeedLogic.step(FeedMemory("8"), Feed("10", 1, events)).second.map { it as Notice.Trouble }
        assertEquals(listOf(false, true), notices.map { it.back })
        assertEquals("photos", notices.first().app)
    }

    @Test fun aRestoredServerStartsOver() {
        val memory = FeedMemory("40", listOf(3))
        val (next, notices) = FeedLogic.step(memory, Feed("3", 1, listOf(asks(3, 1))))
        assertEquals(1, notices.size)
        assertEquals("3", next.cursor)
    }

    @Test fun theMemoryStaysSmall() {
        val events = (1..900).map { FeedEvent(it, kind = "other") }
        val memory = FeedLogic.step(FeedMemory("0"), Feed("900", 1, events)).first
        assertEquals(400, memory.seen.size)
        assertEquals(900, memory.seen.last())
    }
}
