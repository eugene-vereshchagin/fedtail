package online.dmesg.fedtail

import android.graphics.BitmapFactory
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

// "Edit the picture…" (a tester, 102): turned, cropped, lighter or darker, marked with a
// rectangle, an oval, a line, an arrow, a pencil, words — before it is sent. The screen
// only collects the edit; the core (common/imageedit.py) draws the preview shown here and
// the copy that is sent, the same as the windows' and the page's editors.

private val TOOLS = listOf("crop", "rect", "ellipse", "line", "arrow", "pen", "text")
private val COLORS = listOf("#e02020", "#ffd000", "#20c040", "#2080ff", "#ffffff", "#000000")
private val WIDTHS = listOf(0.003f to "img_thin", 0.006f to "img_medium", 0.012f to "img_thick")

/** One mark: its points are fractions (0…1) of the picture as it stands turned. */
private data class Mark(val kind: String, val points: List<Offset>, val color: String,
                        val width: Float, val text: String = "", val size: Float = 0f) {
    fun json(): JSONObject = JSONObject().put("kind", kind)
        .put("points", JSONArray().apply {
            points.forEach { put(JSONArray().put(it.x.toDouble()).put(it.y.toDouble())) }
        })
        .put("color", color).put("width", width.toDouble())
        .apply { if (kind == "text") put("text", text).put("size", size.toDouble()) }
}

private fun colorOf(hex: String) = Color(android.graphics.Color.parseColor(hex))

@Composable
fun PictureEditor(model: AppModel, a: Attachment, onClose: () -> Unit) {
    var tool by remember { mutableStateOf("rect") }
    var color by remember { mutableStateOf(COLORS[0]) }
    var width by remember { mutableStateOf(0.006f) }
    var rotate by remember { mutableStateOf(0) }
    var marks by remember { mutableStateOf(listOf<Mark>()) }
    var crop by remember { mutableStateOf<List<Float>?>(null) }  // left, top, right, bottom
    var undos by remember { mutableStateOf(listOf<String>()) }   // "mark", "crop"
    var bright by remember { mutableStateOf(1f) }
    var contrast by remember { mutableStateOf(1f) }
    var drag by remember { mutableStateOf(listOf<Offset>()) }
    var picture by remember { mutableStateOf<ImageBitmap?>(null) }
    var asking by remember { mutableStateOf<Offset?>(null) }  // the text tool: where
    var saving by remember { mutableStateOf(false) }

    fun edit(withCrop: Boolean): JSONObject = JSONObject().put("rotate", rotate)
        .put("brightness", bright.toDouble()).put("contrast", contrast.toDouble())
        .put("marks", JSONArray().apply { marks.forEach { put(it.json()) } })
        .apply {
            val c = crop
            if (withCrop && c != null) put("crop", JSONArray().apply { c.forEach { put(it.toDouble()) } })
        }

    // the picture as the core makes it, without the crop (drawn over it, dimmed); the
    // sliders ask again only once they stand still a moment
    LaunchedEffect(rotate, marks, bright, contrast) {
        delay(150)
        val bytes = model.imagePreview(a.token, edit(false)) ?: return@LaunchedEffect
        withContext(Dispatchers.Default) {
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
        }?.let { picture = it }
    }

    fun addMark(m: Mark) {
        marks = marks + m
        undos = undos + "mark"
    }

    fun dragDone() {
        val pts = drag
        drag = emptyList()
        if (pts.size < 2) return
        val p = pts.first()
        val q = pts.last()
        if (tool == "crop") {
            val box = listOf(min(p.x, q.x), min(p.y, q.y), max(p.x, q.x), max(p.y, q.y))
            if (box[2] - box[0] >= 0.01f && box[3] - box[1] >= 0.01f) {
                crop = box
                undos = undos + "crop"
            }
            return
        }
        addMark(Mark(tool, if (tool == "pen") pts else listOf(p, q), color, width))
    }

    Dialog(onDismissRequest = onClose, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxWidth(0.96f), shape = RoundedCornerShape(16.dp)) {
            Column(Modifier.padding(12.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(model.imageWord("img_edit_title"), style = MaterialTheme.typography.titleMedium)
                Row(Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    TOOLS.forEach { t ->
                        FilterChip(selected = tool == t, onClick = { tool = t },
                            label = { Text(model.imageWord("img_$t")) })
                    }
                }
                Row(Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    COLORS.forEach { c ->
                        val on = c == color
                        Box(Modifier.size(if (on) 34.dp else 30.dp).clip(CircleShape)
                            .background(colorOf(c))
                            .border(if (on) 3.dp else 1.dp,
                                if (on) MaterialTheme.colorScheme.primary
                                else MaterialTheme.colorScheme.outline, CircleShape)
                            .semantics { contentDescription = model.imageWord("img_color") + " " + c }
                            .clickable { color = c })
                    }
                    Spacer(Modifier.width(4.dp))
                    WIDTHS.forEach { (v, key) ->
                        FilterChip(selected = width == v, onClick = { width = v },
                            label = { Text(model.imageWord(key)) })
                    }
                }
                Box(Modifier.fillMaxWidth().heightIn(min = 120.dp, max = 440.dp),
                    contentAlignment = Alignment.Center) {
                    val pic = picture
                    if (pic == null) CircularProgressIndicator()
                    else Box(Modifier.aspectRatio(pic.width.toFloat() / max(1, pic.height))
                        .pointerInput(tool, color, width) {
                            fun frac(o: Offset, s: IntSize) = Offset(
                                (o.x / max(1, s.width)).coerceIn(0f, 1f),
                                (o.y / max(1, s.height)).coerceIn(0f, 1f))
                            if (tool == "text") {
                                detectTapGestures { o -> asking = frac(o, size) }
                            } else {
                                detectDragGestures(
                                    onDragStart = { o -> drag = listOf(frac(o, size)) },
                                    onDrag = { change, _ ->
                                        change.consume()
                                        val at = frac(change.position, size)
                                        drag = if (tool == "pen") drag + at
                                               else listOf(drag.firstOrNull() ?: at, at)
                                    },
                                    onDragEnd = { dragDone() },
                                    onDragCancel = { drag = emptyList() })
                            }
                        }) {
                        Image(pic, contentDescription = a.alt.ifBlank { null },
                            contentScale = ContentScale.FillBounds, modifier = Modifier.fillMaxSize())
                        Canvas(Modifier.fillMaxSize()) {
                            val w = size.width
                            val h = size.height
                            val dash = PathEffect.dashPathEffect(floatArrayOf(12f, 8f))
                            crop?.let { (x0, y0, x1, y1) ->
                                val shade = Color(0f, 0f, 0f, 0.55f)
                                drawRect(shade, Offset.Zero, Size(w, y0 * h))
                                drawRect(shade, Offset(0f, y1 * h), Size(w, h - y1 * h))
                                drawRect(shade, Offset(0f, y0 * h), Size(x0 * w, (y1 - y0) * h))
                                drawRect(shade, Offset(x1 * w, y0 * h), Size(w - x1 * w, (y1 - y0) * h))
                                drawRect(Color.White, Offset(x0 * w, y0 * h),
                                    Size((x1 - x0) * w, (y1 - y0) * h), style = Stroke(2f, pathEffect = dash))
                            }
                            if (drag.size >= 2) {
                                val c = colorOf(color)
                                val p = drag.map { Offset(it.x * w, it.y * h) }
                                val s = p.first()
                                val e = p.last()
                                val tl = Offset(min(s.x, e.x), min(s.y, e.y))
                                val box = Size(abs(e.x - s.x), abs(e.y - s.y))
                                val st = Stroke(4f, pathEffect = if (tool == "crop") dash else null)
                                when (tool) {
                                    "crop", "rect" -> drawRect(c, tl, box, style = st)
                                    "ellipse" -> drawOval(c, tl, box, style = st)
                                    "pen" -> drawPath(Path().apply {
                                        moveTo(s.x, s.y)
                                        p.drop(1).forEach { lineTo(it.x, it.y) }
                                    }, c, style = st)
                                    else -> drawLine(c, s, e, 4f)
                                }
                            }
                        }
                    }
                }
                Row(Modifier.horizontalScroll(rememberScrollState()),
                    verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = {
                        // what was marked or cut stands on the turned picture: turned with it
                        rotate = (rotate + 90) % 360
                        marks = marks.map { m -> m.copy(points = m.points.map { Offset(1f - it.y, it.x) }) }
                        crop = crop?.let { (x0, y0, x1, y1) -> listOf(1f - y1, x0, 1f - y0, x1) }
                    }) { Text("↻ " + model.imageWord("img_rotate")) }
                    TextButton(enabled = undos.isNotEmpty(), onClick = {
                        val last = undos.last()
                        undos = undos.dropLast(1)
                        if (last == "mark") marks = marks.dropLast(1) else crop = null
                    }) { Text(model.imageWord("img_undo")) }
                    TextButton(onClick = {
                        rotate = 0; marks = emptyList(); crop = null; undos = emptyList()
                        bright = 1f; contrast = 1f
                    }) { Text(model.imageWord("img_reset")) }
                }
                Text(model.imageWord("img_bright"), style = MaterialTheme.typography.bodySmall)
                Slider(value = bright, onValueChange = { bright = it }, valueRange = 0.25f..3f)
                Text(model.imageWord("img_contrast"), style = MaterialTheme.typography.bodySmall)
                Slider(value = contrast, onValueChange = { contrast = it }, valueRange = 0.25f..3f)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    TextButton(onClick = onClose) { Text(stringResource(R.string.cancel)) }
                    Button(enabled = !saving && picture != null, onClick = {
                        saving = true
                        model.applyImageEdit(a, edit(true)) { saving = false; onClose() }
                    }) { Text(stringResource(R.string.ok)) }
                }
            }
        }
    }

    asking?.let { at ->
        var text by remember { mutableStateOf("") }
        AlertDialog(onDismissRequest = { asking = null },
            title = { Text(model.imageWord("img_text")) },
            text = {
                OutlinedTextField(value = text, onValueChange = { text = it },
                    label = { Text(model.imageWord("img_text_q")) })
            },
            confirmButton = {
                TextButton(enabled = text.isNotBlank(), onClick = {
                    asking = null
                    addMark(Mark("text", listOf(at), color, width, text.trim(), width * 8))
                }) { Text(stringResource(R.string.ok)) }
            },
            dismissButton = {
                TextButton(onClick = { asking = null }) { Text(stringResource(R.string.cancel)) }
            })
    }
}
