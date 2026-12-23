@file:OptIn(androidx.compose.material3.ExperimentalMaterial3Api::class)

package com.openvibes.plugway.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.openvibes.plugway.data.App
import com.openvibes.plugway.logic.Words
import kotlinx.coroutines.launch
import java.time.Instant

@Composable
fun Sockets(model: Model) {
    val data = model.apps
    var pulling by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    PullToRefreshBox(
        isRefreshing = pulling,
        onRefresh = {
            pulling = true
            scope.launch {
                model.refresh()
                pulling = false
            }
        },
        modifier = Modifier.fillMaxSize(),
    ) {
        LazyVerticalGrid(
            columns = GridCells.Fixed(3),
            contentPadding = PaddingValues(start = 12.dp, end = 12.dp, bottom = 20.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            item(span = { GridItemSpan(maxLineSpan) }) {
                Column(Modifier.padding(horizontal = 4.dp, vertical = 12.dp)) {
                    Text("Sockets", style = Type.title)
                    data?.totals?.takeIf { it.apps > 0 }?.let {
                        Text(Words.board(it.apps, it.on, it.tokensThrough, it.tokensDirect), style = Type.body, color = skin.dim, modifier = Modifier.padding(top = 4.dp))
                    }
                }
            }
            model.appsError?.let { error ->
                item(span = { GridItemSpan(maxLineSpan) }) { Trouble(error, { scope.launch { model.refresh() } }) }
            }
            if (data == null) {
                if (model.appsError == null) item(span = { GridItemSpan(maxLineSpan) }) { Loading() }
            } else {
                items(data.apps, key = { it.slug }) { SocketTile(model, it, Modifier.animateItem()) }
                item(key = "+") { EmptySocket { model.open(Page.PlugIn) } }
                if (data.apps.isEmpty()) {
                    item(span = { GridItemSpan(maxLineSpan) }) { Hint("Nothing is plugged in yet. The empty socket adds an app.", Modifier.padding(8.dp)) }
                }
            }
        }
    }
}

private val TileShape = RoundedCornerShape(10.dp)
private val TileHeight = 172.dp

@Composable
private fun SocketTile(model: Model, app: App, modifier: Modifier) {
    val rocker = model.rockers["app:${app.slug}"]
    val on = rocker?.shown ?: Words.isOn(app)
    val waiting = rocker?.waiting == true || app.state == "waking"
    Column(
        modifier.opens("app:${app.slug}").clip(TileShape).background(skin.panel).border(1.dp, skin.line, TileShape)
            .clickable(onClickLabel = "Open ${app.name}") { model.open(Page.AppPage(app.slug)) }
            .height(TileHeight).padding(horizontal = 4.dp, vertical = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Sock(if (waiting && on) "waking" else app.state, 66.dp, Modifier.travels("face:${app.slug}"), appColor(app.color))
        Spacer(Modifier.height(4.dp))
        Text(app.name, style = Type.label, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(
            Words.state(app, Instant.now()), style = Type.tiny, maxLines = 1, overflow = TextOverflow.Ellipsis,
            color = when (app.state) {
                "asleep" -> skin.asleep
                "down" -> skin.trouble
                else -> skin.dim
            },
        )
        Spacer(Modifier.weight(1f))
        RockerSwitch(
            on, "${app.name}, power", { model.switchApp(app, on) },
            waiting = waiting, dead = app.state == "down", enabled = app.state != "disconnected",
        )
    }
}

@Composable
private fun EmptySocket(onClick: () -> Unit) {
    val dash = skin.strongLine
    Column(
        Modifier.fillMaxWidth().height(TileHeight).clip(TileShape).clickable(onClick = onClick)
            .drawBehind {
                drawRoundRect(
                    dash, cornerRadius = CornerRadius(10.dp.toPx()),
                    style = Stroke(1.5.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(7.dp.toPx(), 5.dp.toPx()))),
                )
            }
            .padding(8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Box(Modifier.size(56.dp), contentAlignment = Alignment.Center) { Icon(Icons.Add, null, Modifier.size(30.dp), tint = skin.dim) }
        Text("Plug in an app", style = Type.label, textAlign = TextAlign.Center)
    }
}
