package com.openvibes.plugway.logic

import com.openvibes.plugway.data.App
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Numbers, times and the words for an app's state. */
object Words {
    fun num(n: Int): String = "%,d".format(Locale.US, n)

    fun plural(n: Int, one: String, many: String = "${one}s"): String = "${num(n)} ${if (n == 1) one else many}"

    fun instant(iso: String?): Instant? = iso?.let { runCatching { Instant.parse(it) }.getOrNull() }

    /** 14:05 today, "3 Dec, 14:05" otherwise. */
    fun clock(iso: String?, now: Instant, zone: ZoneId = ZoneId.systemDefault()): String {
        val at = instant(iso)?.atZone(zone) ?: return ""
        val time = DateTimeFormatter.ofPattern("HH:mm", Locale.US).format(at)
        return if (at.toLocalDate() == now.atZone(zone).toLocalDate()) time
        else "${DateTimeFormatter.ofPattern("d MMM", Locale.US).format(at)}, $time"
    }

    fun ago(iso: String?, now: Instant): String {
        val at = instant(iso) ?: return "never"
        val s = (now.epochSecond - at.epochSecond).coerceAtLeast(0)
        return when {
            s < 45 -> "just now"
            s < 3600 -> "${(s / 60).coerceAtLeast(1)} min ago"
            s < 86400 -> "${s / 3600} h ago"
            else -> plural((s / 86400).toInt(), "day") + " ago"
        }
    }

    fun until(iso: String?, now: Instant): String {
        val at = instant(iso) ?: return ""
        val s = (at.epochSecond - now.epochSecond).coerceAtLeast(0)
        return when {
            s < 60 -> "under a minute"
            s < 5400 -> "${(s + 30) / 60} min"
            else -> "${(s + 1800) / 3600} h"
        }
    }

    fun ms(n: Int): String = if (n < 1000) "$n ms" else "%.1f s".format(Locale.US, n / 1000.0)

    fun size(chars: Int): String = when {
        chars < 1000 -> num(chars)
        chars < 10000 -> "%.1fk".format(Locale.US, chars / 1000.0)
        else -> "${(chars + 500) / 1000}k"
    }

    fun words(text: String): Int = text.trim().split(Regex("\\s+")).count { it.isNotEmpty() }

    fun tokens(text: String): Int = (text.length + 3) / 4

    /** Whether agents may use it at all: asleep counts, because a call wakes it. */
    fun isGiven(app: App): Boolean = app.state != "off" && app.state != "disconnected"

    private val names = mapOf("on" to "On", "waking" to "Waking up", "asleep" to "Asleep", "off" to "Off", "down" to "Down", "disconnected" to "Hidden")

    /** The few words under a socket. */
    fun state(app: App, now: Instant): String = when {
        app.state == "on" && app.held -> "Stays on"
        app.state == "on" && app.sleepsAt != null -> "Sleeps in ${until(app.sleepsAt, now)}"
        else -> names[app.state] ?: app.state
    }

    /** The sentence on an app's page. */
    fun sentence(app: App, now: Instant, zone: ZoneId = ZoneId.systemDefault()): String {
        val since = app.stateSince?.let { " since ${clock(it, now, zone)}" } ?: ""
        return when (app.state) {
            "on" -> when {
                app.held -> "On$since. You woke it, so it stays on until you let it sleep."
                app.sleepsAt != null -> "On$since. Falls asleep in ${until(app.sleepsAt, now)} if no agent calls it."
                else -> "On$since."
            }
            "waking" -> app.wakeMs?.let { "Waking up. This usually takes ${ms(it)}." } ?: "Waking up."
            "asleep" -> if (app.wakeRule == "ask") "Asleep$since. An agent that needs it asks you first." else "Asleep$since. It wakes when an agent calls it."
            "off" -> "Off$since. Its server is stopped, and no agent can wake it."
            "down" -> "Down$since. ${app.error ?: "It should be on, but it doesn't answer."}"
            else -> "Hidden from agents$since." + if (app.transport == "stdio") "" else " Its server is left as it is."
        }
    }

    /** The sentence above the sockets. */
    fun board(apps: Int, awake: Int, through: Int, direct: Int): String {
        val first = "${plural(apps, "app")}, ${if (awake == 0) "none" else num(awake)} awake."
        return if (direct > through) "$first Your agents start with ${num(through)} tokens instead of ${num(direct)}." else first
    }
}
