package com.openvibes.plugway

import com.openvibes.plugway.logic.Rocker
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RockerTest {
    @Test fun itTipsAtOnceAndSettlesWhenTheServerSaysSo() {
        val (tipped, send) = Rocker(false).flip()
        assertEquals(true, send)
        assertTrue(tipped.shown && tipped.waiting)
        val (done, again) = tipped.accepted(true)
        assertNull(again)
        assertEquals(Rocker(true), done)
    }

    @Test fun refusedTipsBack() {
        val back = Rocker(false).flip().first.refused()
        assertFalse(back.shown)
        assertFalse(back.waiting)
    }

    @Test fun aTapWhileWaitingIsSentAfterwards() {
        val once = Rocker(false).flip().first
        val (twice, send) = once.flip()
        assertNull(send)
        assertFalse(twice.shown)
        val (next, then) = twice.accepted(true)
        assertEquals(false, then)
        assertTrue(next.waiting)
        assertEquals(Rocker(false), next.accepted(false).first)
    }

    @Test fun twoMoreTapsEndWhereTheyStarted() {
        val (rocker, send) = Rocker(false).flip().first.flip().first.flip()
        assertNull(send)
        assertEquals(Rocker(true) to null, rocker.accepted(true))
    }

    @Test fun aFailedSecondRequestTipsBackToWhatTheFirstReached() {
        val next = Rocker(false).flip().first.flip().first.accepted(true).first
        assertEquals(Rocker(true), next.refused())
    }

    @Test fun newsMovesARestingSwitchOnly() {
        assertTrue(Rocker(false).report(true).shown)
        val waiting = Rocker(false).flip().first.report(false)
        assertTrue(waiting.shown)
        assertFalse(waiting.server)
    }

    @Test fun theServerHasTheLastWord() {
        assertFalse(Rocker(false).flip().first.accepted(false).first.shown)
    }
}
