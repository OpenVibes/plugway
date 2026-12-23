package com.openvibes.plugway.logic

/**
 * A rocker switch that tips at once and settles when the server confirms. While a request is out, further
 * taps are remembered and sent afterwards, and what the server reports is only remembered.
 */
data class Rocker(
    /** What the server last said. */
    val server: Boolean,
    /** What the switch shows. */
    val shown: Boolean = server,
    /** The value on its way to the server, if one is. */
    val sending: Boolean? = null,
    /** What was true before the request, to tip back to. */
    private val confirmed: Boolean = server,
) {
    val waiting: Boolean get() = sending != null

    /** A tap. The second value is what to send now, or null while another request is out. */
    fun flip(): Pair<Rocker, Boolean?> {
        val want = !shown
        return if (sending != null) copy(shown = want) to null else copy(shown = want, sending = want, confirmed = shown) to want
    }

    /** The server took the value that was sent and says the app is now [on]. The second value is what has to be sent next. */
    fun accepted(on: Boolean): Pair<Rocker, Boolean?> {
        val sent = sending ?: return report(on) to null
        return if (shown != sent) copy(server = on, sending = shown, confirmed = sent) to shown
        else Rocker(server = on) to null
    }

    /** Refused, unreachable or called off: tip back. */
    fun refused(): Rocker = Rocker(server = confirmed)

    /** News from the server. */
    fun report(on: Boolean): Rocker = if (sending == null) Rocker(server = on) else copy(server = on)
}
