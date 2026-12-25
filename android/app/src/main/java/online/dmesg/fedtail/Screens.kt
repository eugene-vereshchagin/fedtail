package online.dmesg.fedtail

import androidx.compose.foundation.selection.toggleable
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.Dp
import androidx.compose.runtime.SideEffect
import androidx.compose.material3.VerticalDivider
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Switch
import androidx.compose.material3.AssistChip
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.material3.LocalTextStyle
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.unit.IntSize
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import coil.compose.AsyncImage
import androidx.compose.foundation.background
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.layout.offset
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Badge
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.NavigationDrawerItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable
fun App(model: AppModel, openBrowser: (String) -> Unit, share: (String) -> Unit = {}) {
    val snack = remember { SnackbarHostState() }
    LaunchedEffect(model.message) {
        model.message?.let {
            snack.showSnackbar(it)
            model.message = null
        }
    }
    // the lane's and the thread's place in their lists outlive what opens over them
    // (the editor, a picture): back there, they stand where they stood
    val laneState = rememberLazyListState()
    val threadState = rememberLazyListState()
    SideEffect { model.browse = openBrowser; model.shareFile = share }
    AskDialogs(model)
    when (val s = model.screen) {
        Screen.Starting -> Centered { Starting(model.startingNote, model.startingStage) }
        is Screen.Failed -> Problem(s.text)
        Screen.Login -> Scaffold(snackbarHost = { SnackbarHost(snack) }) { pad ->
            Login(model, openBrowser, Modifier.padding(pad))
        }
        Screen.Main -> BoxWithConstraints(Modifier.fillMaxSize().letGoOfSelection()) {
            val cols = columnsFor(model.layoutPref, maxWidth)
            SideEffect { model.columns = cols }
            LaunchedEffect(cols) {
                if (cols > 1) model.openStartLane() else model.closeStartLane()
            }
            BackHandler(enabled = model.place != null || (cols == 1 && model.current != null)) {
                model.back()
            }
            val p = model.place
            when {
                // over everything, whatever the width
                p is Place.Media -> MediaViewer(p, close = { model.back() }, openBrowser)
                p is Place.TextFile -> TextFileScreen(p, model.textFileBody,
                    close = { model.back() }, openBrowser)
                p == Place.Settings -> SettingsPlace(model, snack)
                p == Place.SelfCheck -> SelfCheckPlace(model, snack, share)
                p == Place.Config -> ConfigPlace(model, snack)
                cols == 1 -> when (p) {
                    null -> if (model.current == null) HubScreen(model, snack)
                            else LaneScreen(model, snack, openBrowser, laneState)
                    else -> SidePlace(model, p, snack, openBrowser, threadState)
                }
                else -> Columns(model, snack, openBrowser, laneState, cols, p, threadState)
            }
        }
    }
}

/** How many columns: phone.layout, and what the width fits (a forced count only if it does). */
fun columnsFor(pref: String, width: Dp): Int {
    val fits = when {
        width >= 900.dp -> 3
        width >= 560.dp -> 2
        else -> 1
    }
    return when (pref) {
        "one" -> 1
        "two" -> minOf(2, fits)
        "three" -> fits
        else -> when {  // auto: three only on a wide tablet, two from a phone on its side up
            width >= 1000.dp -> 3
            width >= 600.dp -> 2
            else -> 1
        }
    }
}

/**
 * A tablet (or a phone on its side): the overview, the lane and — on a wide screen — the
 * thread side by side, as the desktop's columns. The editor opens where the thread would.
 */
@Composable
private fun Columns(
    model: AppModel, snack: SnackbarHostState, openBrowser: (String) -> Unit,
    laneState: LazyListState, cols: Int, p: Place?, threadState: LazyListState,
) {
    Row(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        Box(Modifier.width(if (cols >= 3) 300.dp else 320.dp).fillMaxHeight()) {
            HubScreen(model, snack, pane = true)
        }
        VerticalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        val side = p != null
        Box(Modifier.weight(1f).fillMaxHeight()) {
            when {
                cols == 2 && p != null -> SidePlace(model, p, snack, openBrowser, threadState)
                model.current != null -> LaneScreen(model, snack, openBrowser, laneState, pane = true)
                else -> Hint(stringResource(R.string.pick_lane))
            }
        }
        if (cols >= 3) {
            VerticalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            Box(Modifier.width(420.dp).fillMaxHeight()) {
                if (side && p != null) SidePlace(model, p, snack, openBrowser, threadState)
                else Hint(stringResource(R.string.pick_post))
            }
        }
    }
}

/** What opens over the lane — beside it, on a wide screen. */
@Composable
private fun SidePlace(
    model: AppModel, p: Place, snack: SnackbarHostState, openBrowser: (String) -> Unit,
    threadState: LazyListState,
) {
    when (p) {
        is Place.Thread -> ThreadPlace(model, snack, openBrowser, threadState)
        is Place.Compose -> ComposePlace(model, p, snack)
        is Place.Page -> PagePlace(model, p, snack, openBrowser)
        is Place.Profile -> ProfilePlace(model, p, snack, openBrowser)
        Place.Menu -> PlacesMenuPlace(model, snack)
        else -> {}
    }
}

@Composable
private fun Hint(text: String) {
    Box(Modifier.fillMaxSize().padding(32.dp), contentAlignment = Alignment.Center) {
        Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun Centered(content: @Composable () -> Unit) {
    Surface(Modifier.fillMaxSize()) {
        Box(contentAlignment = Alignment.Center) { content() }
    }
}

/** The start, as the windows' curtain: the opossum swinging from the first frame, the
 *  words under it — before Python, the core and the lanes are up. */
@Composable
private fun Starting(note: String = "", stage: String = "") {
    Column(Modifier.padding(horizontal = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Possum(swinging = true)
        // what is waited for now (the server, "the lanes: Home (3 of 12)"); before the
        // core can say — the app's own words
        Text(stage.ifEmpty { stringResource(R.string.starting) },
            color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
        if (note.isNotEmpty())  // the server not answering: tried again (common/connecting)
            Text(note, color = MaterialTheme.colorScheme.error, textAlign = TextAlign.Center,
                style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
private fun Problem(text: String) {
    Surface(Modifier.fillMaxSize()) {
        Column(Modifier.padding(16.dp).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Spacer(Modifier.height(32.dp))
            Text(stringResource(R.string.core_failed), style = MaterialTheme.typography.headlineSmall,
                color = MaterialTheme.colorScheme.error)
            Card(Modifier.fillMaxWidth()) {
                Text(text, Modifier.padding(16.dp), fontFamily = FontFamily.Monospace,
                    style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

/** A place over the lane: a bar with ← and a title, maybe an action on the right. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PlaceScaffold(
    title: String, model: AppModel, snack: SnackbarHostState,
    actions: @Composable () -> Unit = {},
    onRefresh: (() -> Unit)? = null, // ⟳ in the bar: the place asked anew, the server too
    subtitle: String = "",  // a small line under the title (a thread: how many posts)
    content: @Composable (Modifier) -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(title, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        if (subtitle.isNotBlank()) Text(subtitle, fontSize = 12.sp, maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                },
                navigationIcon = {
                    IconButton(onClick = { model.back() }) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, stringResource(R.string.back))
                    }
                },
                actions = {
                    onRefresh?.let { r ->
                        IconButton(onClick = r) {
                            ThemedIcon("refresh", Icons.Filled.Refresh, stringResource(R.string.refresh))
                        }
                    }
                    actions()
                })
        },
        snackbarHost = { SnackbarHost(snack) },
    ) { pad -> content(Modifier.padding(pad).fillMaxSize()) }
}

// ---- logging in --------------------------------------------------------------------------

@Composable
private fun Login(model: AppModel, openBrowser: (String) -> Unit, modifier: Modifier) {
    var code by androidx.compose.runtime.saveable.rememberSaveable { mutableStateOf("") }
    Column(modifier.fillMaxSize().padding(24.dp).verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(16.dp)) {
        Spacer(Modifier.height(24.dp))
        Text("fedtail", style = MaterialTheme.typography.displaySmall)
        Text(stringResource(R.string.login_intro), style = MaterialTheme.typography.bodyLarge)
        OutlinedTextField(
            value = model.loginServer, onValueChange = { model.loginServer = it },
            label = { Text(stringResource(R.string.login_server)) },
            placeholder = { Text("social.example") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri,
                imeAction = ImeAction.Go),
            keyboardActions = KeyboardActions(onGo = { model.beginLogin(openBrowser) }),
            modifier = Modifier.fillMaxWidth())
        // an account is made on a server, not here: where to find one (net.signup_url)
        model.signup?.takeIf { !model.loginWaiting }?.let { (url, text, label) ->
            Text(text, style = MaterialTheme.typography.bodyMedium)
            TextButton(onClick = { openBrowser(url) }) { Text(label) }
        }
        if (model.loginProxyField) {  // net.proxy_at_login: before the first request
            OutlinedTextField(
                value = model.loginProxy, onValueChange = { model.loginProxy = it },
                label = { Text(stringResource(R.string.login_proxy)) },
                placeholder = { Text("socks5h://127.0.0.1:1080") }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.fillMaxWidth())
        }
        Button(onClick = { model.beginLogin(openBrowser) },
            enabled = !model.loginBusy && model.loginServer.isNotBlank(),
            modifier = Modifier.fillMaxWidth()) {
            Text(stringResource(R.string.login_go))
        }
        // here, not a snackbar: that one hides under the keyboard and goes by itself
        model.loginError?.let {
            Text(it, color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodyMedium)
        }
        if (model.loginFinishing) {
            Text(stringResource(R.string.login_finishing), style = MaterialTheme.typography.bodyMedium)
        } else if (model.loginWaiting) {
            HorizontalDivider()
            Text(stringResource(if (model.loginNeedsCode) R.string.login_paste
                                else R.string.login_waiting),
                style = MaterialTheme.typography.bodyMedium)
            OutlinedTextField(value = code, onValueChange = { code = it },
                label = { Text(stringResource(R.string.login_code)) }, singleLine = true,
                modifier = Modifier.fillMaxWidth())
            OutlinedButton(onClick = { model.finishLogin(code) },
                enabled = code.isNotBlank() && !model.loginBusy,
                modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.login_code_go))
            }
        }
        if (model.loginBusy) CircularProgressIndicator()
    }
}

// ---- a thread ----------------------------------------------------------------------------

@Composable
private fun ThreadPlace(
    model: AppModel, snack: SnackbarHostState, openBrowser: (String) -> Unit, state: LazyListState,
) {
    val focus = (model.place as? Place.Thread)?.focus
    val act = model.cardActions(openBrowser, cwOpen = model.threadCwOpen)
    val root = model.threadPosts.firstOrNull()
    val head = model.threadHead
    val scope = rememberCoroutineScope()
    val nextWent = remember(head) { mutableStateOf<String?>(null) }  // the last press's
    val alias = root?.alias?.takeIf { it.isNotBlank() }
    // NOTES/21: the head's count and Follow sit in the bar, by "Thread #id"; the post's
    // first words aren't said again over the post itself (they read as a post the first
    // one only answers)
    PlaceScaffold(stringResource(R.string.thread) + (alias?.let { " #$it" } ?: ""), model,
        snack, onRefresh = { model.refreshTop() },
        subtitle = head?.optString("info")?.removeSuffix(alias?.let { " · #$it" } ?: "") ?: "",
        actions = {
        // ui.thread_tools: the core names the buttons, the phone draws what it is given
        val tools = head?.optJSONObject("tools")
        head?.takeIf { tools?.optBoolean("subscribe", true) ?: true }?.let { h ->
            val words = h.optString("sub")
            if (h.optBoolean("subscribed")) OutlinedButton(onClick = { model.toggleThreadSub() },
                contentPadding = PaddingValues(horizontal = 12.dp)) { Text(words, maxLines = 1) }
            else Button(onClick = { model.toggleThreadSub() },
                contentPadding = PaddingValues(horizontal = 12.dp)) { Text(words, maxLines = 1) }
        }
        // every warning of the thread open at once (and closed again)
        if ((tools?.optBoolean("cw_all", true) ?: true) &&
            model.threadPosts.any { it.warning.isNotBlank() }) {
            val cwWords = stringResource(R.string.open_warnings)
            IconButton(onClick = { model.threadCwOpen = !model.threadCwOpen },
                modifier = Modifier.semantics { contentDescription = cwWords }) {
                Text(if (model.threadCwOpen) "⚠✓" else "⚠", fontSize = 16.sp)
            }
        }
    }) { mod ->
        Box(mod.background(MaterialTheme.colorScheme.surface)) {
            // aimed when opened (on the post tapped) or after a reply (on the reply); coming
            // back from the editor or a picture it stays where it was
            LaunchedEffect(model.threadOpening) {
                if (model.threadOpening == model.threadAimed) return@LaunchedEffect
                val want = model.threadAimAt ?: focus
                model.unfoldFor(want)  // (aimed into a folded branch: it opens)
                val i = model.threadShown.indexOfFirst { it.sid == want || it.id == want }
                    .takeIf { it >= 0 } ?: model.threadShown.indexOfFirst { it.sid == focus }
                // the head is the list's first item, always (below): every post one further
                if (i >= 0) state.scrollToItem(i + 1)
                model.threadAimed = model.threadOpening
                model.threadAimAt = null
            }
            // "in reply to /12" tapped on a card: that comment brought on top (unfolded)
            LaunchedEffect(model.threadGoTo) {
                val to = model.threadGoTo ?: return@LaunchedEffect
                model.threadGoTo = null
                model.unfoldFor(to)
                val i = model.threadShown.indexOfFirst { it.id == to }
                if (i >= 0) state.animateScrollToItem(i + 1)
            }
            MarkWhileScrolling(state, model.markOnScroll, model.dwellMs) { model.markRead(it, inThread = true) }
            if (model.threadPosts.isEmpty()) Centered {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    CircularProgressIndicator()
                    if (model.threadProgress.isNotBlank()) Text(model.threadProgress,
                        fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(top = 12.dp))
                }
            }
            else PostList(model.threadShown, state, null, act, model.hideSensitive,
                thread = true, focus = focus,
                // its place is there with no head yet too: the list could be drawn once
                // before the head came to it, and the aim, one further for the head, stood
                // on the next comment (23.12)
                header = { head?.let { ThreadHead(it, model.threadProgress) } })
            // "to the next new one" (NOTES/15), floating over the thread so it is at hand
            // wherever one reads (in the head it scrolled away with the post): the core
            // named the next new comment after every post — none after it, the first
            // above —; here only the card on top is found, and the arrow says which way
            val nextMap = head?.optJSONObject("next_new")
            if (nextMap != null && nextMap.length() > 0 && model.threadPosts.isNotEmpty()) {
                val posts = model.threadShown
                val idx = { id: String? -> posts.indexOfFirst { it.id == id } }
                val nextTo by remember(posts, nextMap) { derivedStateOf {
                    // the head is the list's first item: the card on top is one less
                    var from = posts.getOrNull((state.firstVisibleItemIndex - 1)
                        .coerceAtLeast(0))?.id
                    val went = nextWent.value
                    if (went != null && idx(went) > idx(from)) from = went
                    from?.let { nextMap.optString(it).takeIf { s -> s.isNotBlank() } }
                } }
                val to = nextTo
                if (to != null) {
                    val up = idx(to) in 0 until (state.firstVisibleItemIndex - 1)
                    val words = head.optString("next_new_label").removePrefix("↓ ")
                    SmallFloatingActionButton(onClick = {
                        model.unfoldFor(to)  // the next new one sits in a folded branch
                        val i = model.threadShown.indexOfFirst { it.id == to }
                        if (i >= 0) {
                            nextWent.value = to
                            scope.launch { state.animateScrollToItem(i + 1) }
                        }
                    },
                        containerColor = MaterialTheme.colorScheme.secondaryContainer,
                        contentColor = MaterialTheme.colorScheme.onSecondaryContainer,
                        modifier = Modifier.align(Alignment.BottomEnd)
                            .padding(end = 16.dp,
                                bottom = if (root != null && model.threadReplyBar) 80.dp else 16.dp)
                            .semantics { contentDescription = words }) {
                        Text((if (up) "↑ " else "↓ ") + head.optInt("next_new_n"), fontSize = 15.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 10.dp))
                    }
                }
            }
            // a reply to the thread, by the thumb (09.11): whom it answers and who will see
            // it said; a tap — the editor, the post answered above its text. Any comment is
            // answered from its own ↩.
            // (phone.thread_reply_bar off: no bar; the ↩ by each comment stays)
            root?.takeIf { model.threadReplyBar }?.let { r ->
                val words = stringResource(R.string.reply_in_thread, r.handle)
                Surface(Modifier.align(Alignment.BottomCenter).fillMaxWidth(),
                    color = MaterialTheme.colorScheme.surface, shadowElevation = 6.dp) {
                    Row(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
                        Column(Modifier.weight(1f).heightIn(min = 48.dp)
                            .clip(corners(24.dp))
                            .background(MaterialTheme.colorScheme.surfaceVariant)
                            .clickable { act.reply(r) }
                            .semantics(mergeDescendants = true) { role = Role.Button }
                            .padding(horizontal = 18.dp, vertical = 6.dp),
                            verticalArrangement = Arrangement.Center) {
                            Text(words, fontSize = 15.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(stringResource(R.string.vis_as_parent_short), fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
            }
        }
    }
}

/** The windows' head over a thread, what of it isn't in the bar (the count and Follow
 *  are there): why it reaches me when not followed, the replies being fetched ("to the
 *  next new one" floats over the thread). None of these — nothing: the thread starts
 *  with its post. */
@Composable
private fun ThreadHead(head: org.json.JSONObject, progress: String) {
    val via = head.optString("via")
    if (via.isBlank() && progress.isBlank()) return
    Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp)) {
        if (via.isNotBlank()) Text(via, fontSize = 12.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (progress.isNotBlank()) Text(progress, fontSize = 12.sp,  // threads.thread_progress
            color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(top = 4.dp))
        HorizontalDivider(Modifier.padding(top = 4.dp), color = MaterialTheme.colorScheme.outlineVariant)
    }
}

// ---- writing -----------------------------------------------------------------------------

private val VISIBILITIES = listOf(
    "public" to R.string.vis_public, "unlisted" to R.string.vis_unlisted,
    "followers" to R.string.vis_followers, "direct" to R.string.vis_direct)

@OptIn(ExperimentalLayoutApi::class, androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
private fun ComposePlace(model: AppModel, place: Place.Compose, snack: SnackbarHostState) {
    val title = stringResource(when {
        model.editId != null -> R.string.edit_post
        place.replyTo == null -> R.string.new_post
        else -> R.string.reply
    })
    val pick = rememberLauncherForActivityResult(
        ActivityResultContracts.PickMultipleVisualMedia(maxOf(2, model.maxMedia()))) { uris ->
        if (uris.isNotEmpty()) model.attach(uris)
    }
    val editing = model.editId != null
    // kept as it goes (post.drafts_autosave): a moment after the typing stops
    LaunchedEffect(model.composeText, model.composeCw, model.composeCwOn, model.composeVisibility,
        model.composeLang, model.pollOn, model.pollOptions, model.composeSensitive,
        model.composePictures) {
        delay(model.autosaveMs())  // post.autosave_ms, as the windows wait
        model.saveDraft()
    }
    // another place over it (Drafts): what the timer hasn't kept yet is kept now
    androidx.compose.runtime.DisposableEffect(Unit) { onDispose { model.saveDraft() } }
    val context = androidx.compose.ui.platform.LocalContext.current
    PlaceScaffold(title, model, snack, actions = {
        // post.editor_parts "more": the ⋯'s own entries (discard) go with it
        if (model.editorOn("more")) IconButton(onClick = { model.discard() }) {
            Icon(Icons.Filled.Delete, stringResource(R.string.discard))
        }
        val previewWords = stringResource(R.string.preview)
        // a word, not an eye: the eye is the threads' lane (09.11)
        if (model.previewOn()) TextButton(onClick = { model.preview() },  // post.preview
            enabled = model.composeText.isNotBlank()) {
            Text(previewWords)
        }
        IconButton(onClick = { model.send() },
            enabled = !model.sending && model.uploading == 0 && model.canSend()) {
            ThemedIcon("send", Icons.AutoMirrored.Filled.Send, stringResource(R.string.send))
        }
    }) { mod ->
        Column(mod.padding(16.dp).imePadding().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            // the text with its cursor: what is typed right before it is completed, and
            // where a quoted piece of the post answered goes
            var emojiOpen by remember { mutableStateOf(false) }
            var field by remember { mutableStateOf(TextFieldValue(model.composeText,
                TextRange(model.composeText.length))) }
            if (field.text != model.composeText) {  // set from outside (a quote, a redraft)
                val at = model.composeCursor.takeIf { it in 0..model.composeText.length }
                    ?: model.composeText.length
                field = TextFieldValue(model.composeText, TextRange(at))
            }
            val quoteScope = rememberCoroutineScope()
            place.replyTo?.let { answered ->
                // the post answered, in a box of its own: its start always in sight; a
                // long one opens whole, and there a piece of it is selected and "❝ Quote
                // in reply" puts it where the cursor is (the windows' quoting)
                var whole by remember(answered.sid) { mutableStateOf(false) }
                var cut by remember(answered.sid) { mutableStateOf(false) }
                var shown by remember(answered.sid) { mutableStateOf(TextFieldValue(answered.text)) }
                Surface(color = MaterialTheme.colorScheme.surfaceVariant,
                    shape = MaterialTheme.shapes.medium, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
                        Text("↳ @${answered.handle}", style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.primary)
                        if (!whole) {
                            Text(answered.text, maxLines = 6, overflow = TextOverflow.Ellipsis,
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                onTextLayout = { cut = it.hasVisualOverflow },
                                modifier = Modifier.fillMaxWidth().clickable { whole = true })
                        } else {
                            BasicTextField(value = shown,
                                onValueChange = { shown = it.copy(text = answered.text) },
                                readOnly = true,
                                textStyle = MaterialTheme.typography.bodyMedium.copy(
                                    color = MaterialTheme.colorScheme.onSurfaceVariant),
                                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp))
                        }
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            if (cut || whole) TextButton(onClick = { whole = !whole }) {
                                Text(stringResource(if (whole) R.string.reply_less
                                                    else R.string.reply_more))
                            }
                            if (whole) TextButton(enabled = !shown.selection.collapsed, onClick = {
                                val piece = shown.text.substring(shown.selection.min, shown.selection.max)
                                quoteScope.launch {
                                    val got = Core.quoteLines(piece.trim())
                                    val quoted = if (Core.failed(got) == null) got.optString("text")
                                                 else piece.trim().lines().joinToString("\n") { "> $it" } + "\n\n"
                                    val at = field.selection.max
                                    val text = field.text.substring(0, at) + quoted + field.text.substring(at)
                                    field = TextFieldValue(text, TextRange(at + quoted.length))
                                    model.composeText = text
                                }
                            }) { Text(stringResource(R.string.quote_in_reply)) }
                        }
                        if (whole) Text(stringResource(R.string.reply_whole),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            if (model.quoteOf.isNotBlank()) {
                Text("❝ " + model.quoteOf, style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (!editing && model.editorOn("visibility")) {  // post.editor_parts
                // wrapped, not scrolled sideways: with big letters "Direct" stood past the
                // screen's edge and nothing said there was a fourth (24.11)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    VISIBILITIES.forEach { (word, label) ->
                        FilterChip(selected = model.composeVisibility == word,
                            onClick = { model.composeVisibility = word },
                            label = { Text(stringResource(label)) })
                    }
                    // Friendica: my circles ("Circle: name"), the core's list
                    model.circles().forEach { (word, label) ->
                        FilterChip(selected = model.composeVisibility == word,
                            onClick = { model.composeVisibility = word },
                            label = { Text(label) })
                    }
                }
                if (place.replyTo != null && model.composeVisibility == null) {
                    Text(stringResource(R.string.vis_as_parent), style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            val from = model.fromAccounts()
            // a reply too: it may go from another account (the core starts at the one
            // that got the post — draft_start's "account"), as the windows' and the page's
            if (from.isNotEmpty() && !editing) {
                Row(Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    from.forEachIndexed { i, (key, words) ->
                        FilterChip(selected = (model.composeFrom ?: from.first().first) == key,
                            onClick = { model.composeFrom = key }, label = { Text(words) })
                    }
                }
            }
            if (model.titleOn() && !editing) {  // Friendica: the post's title over the text
                OutlinedTextField(value = model.composeTitle, onValueChange = { model.composeTitle = it },
                    label = { Text(stringResource(R.string.title_label)) }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
            }
            if (model.composeCwOn) {
                OutlinedTextField(value = model.composeCw, onValueChange = { model.composeCw = it },
                    label = { Text(stringResource(R.string.cw_label)) }, singleLine = true,
                    modifier = Modifier.fillMaxWidth())
            }
            var offer by remember { mutableStateOf<Pair<String, List<Pair<String, String>>>?>(null) }
            var offerPics by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
            // the offers have a strip of their own while the text is typed: it came and
            // went above the field and the field jumped down and up at every letter (28.11)
            var typing by remember { mutableStateOf(false) }
            LaunchedEffect(field.text, field.selection) {
                // the last offer stays till the next one comes (it blinked out at each letter)
                if (!field.selection.collapsed) { offer = null; return@LaunchedEffect }
                val before = field.text.substring(0, field.selection.start)
                if (before.isEmpty() || before.last().isWhitespace()) {
                    offer = null; return@LaunchedEffect
                }
                delay(200)
                val got = Core.complete(before.substringAfterLast('\n'))
                val items = got.optJSONArray("items")
                if (items == null) { offer = null; return@LaunchedEffect }
                val list = (0 until items.length()).map {
                    val o = items.getJSONObject(it)
                    o.optString("insert") to o.optString("label")
                }
                offerPics = (0 until items.length()).map { items.getJSONObject(it) }
                    .filter { it.optString("picture").isNotBlank() }
                    .associate { it.optString("insert") to it.optString("picture") }
                offer = if (list.isNotEmpty()) got.optString("word") to list else null
            }
            if (typing || offer != null) Box(Modifier.fillMaxWidth().height(48.dp),
                contentAlignment = Alignment.CenterStart) { offer?.let { (word, items) ->
                Row(Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    items.forEach { (insert, label) ->
                        AssistChip(onClick = {
                            val end = field.selection.start
                            val start = (end - word.length).coerceAtLeast(0)
                            val text = field.text.substring(0, start) + insert + " " + field.text.substring(end)
                            val at = start + insert.length + 1
                            field = TextFieldValue(text, TextRange(at))
                            model.composeText = text
                            offer = null
                        }, label = { Text(label, maxLines = 1) }, leadingIcon = offerPics[insert]?.let { url ->
                            { AsyncImage(model = url, contentDescription = null, modifier = Modifier.size(20.dp)) }
                        })
                    }
                }
            } }
            // the formatting buttons (post.format_bar): what each does is the desktop's;
            // where they stand — beside the text (a column), above or below it (a row)
            val formats = model.formatBar()
            val formatPlace = model.formatPlace()
            val scope = rememberCoroutineScope()
            val formatButton: @Composable (Triple<String, String, String>) -> Unit = { (name, face, tip) ->
                TextButton(onClick = {
                    scope.launch {
                        val got = Core.formatText(name, field.text,
                            field.selection.min, field.selection.max)
                        if (Core.failed(got) != null) return@launch
                        val text = got.optString("text")
                        field = TextFieldValue(text,
                            TextRange(got.optInt("start"), got.optInt("end")))
                        model.composeText = text
                    }
                }, modifier = Modifier.semantics { contentDescription = tip }) {
                    Text(face, style = when (name) {
                        "bold" -> LocalTextStyle.current.copy(fontWeight = FontWeight.Bold)
                        "italic" -> LocalTextStyle.current.copy(fontStyle = FontStyle.Italic)
                        "strike" -> LocalTextStyle.current.copy(
                            textDecoration = TextDecoration.LineThrough)
                        "code" -> LocalTextStyle.current.copy(fontFamily = FontFamily.Monospace)
                        else -> LocalTextStyle.current
                    })
                }
            }
            val formatRow: @Composable () -> Unit = {
                if (formats.isNotEmpty()) Row(Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    formats.forEach { formatButton(it) }
                }
            }
            val formatColumn: @Composable () -> Unit = {
                // no scroll of its own: the editor scrolls already, and a scrolling column
                // inside a scrolling one has no height to measure — Compose throws (28.10:
                // every reply crashed). Seven buttons fit beside the text anyway.
                if (formats.isNotEmpty()) Column {
                    formats.forEach { formatButton(it) }
                }
            }
            // typing at the end, the field grows under the keyboard and the screen didn't
            // follow (08.11: what was typed went out of sight below): its bottom — the
            // last line and the count — is brought into view as it grows
            val bring = remember { BringIntoViewRequester() }
            var fieldSize by remember { mutableStateOf(IntSize.Zero) }
            var focused by remember { mutableStateOf(false) }
            LaunchedEffect(field.text, fieldSize, focused) {
                if (!focused || fieldSize.height == 0 || !field.selection.collapsed ||
                    field.selection.end != field.text.length) return@LaunchedEffect
                val h = fieldSize.height.toFloat()
                bring.bringIntoView(Rect(0f, (h - 1f).coerceAtLeast(0f), fieldSize.width.toFloat(), h))
            }
            val textField: @Composable (Modifier) -> Unit = { mod ->
            OutlinedTextField(value = field, onValueChange = { field = it; model.composeText = it.text },
                readOnly = model.sendingThis(),  // what was typed now would go with the editor
                modifier = mod.heightIn(min = 160.dp).bringIntoViewRequester(bring)
                    .onSizeChanged { fieldSize = it }
                    .onFocusChanged { focused = it.isFocused; typing = it.isFocused },
                placeholder = { Text(stringResource(R.string.write_here)) },
                supportingText = {
                    // the windows' count once asked (a chain: part by part), till then the length
                    val cw = if (model.composeCwOn) model.composeCw else ""
                    val n = model.composeCounted?.takeIf { it.first == model.composeText &&
                            it.second == cw }?.third
                        ?: (model.composeText.length + cw.length)
                    Column {
                        // post.char_counter: the count, or over the limit with none, a line
                        if (model.counterShown()) Text("$n / ${model.charLimit()}",
                            color = if (n > model.charLimit()) MaterialTheme.colorScheme.error
                                    else MaterialTheme.colorScheme.onSurfaceVariant)
                        else if (n > model.charLimit() && model.composeOver.isNotBlank())
                            Text(model.composeOver, color = MaterialTheme.colorScheme.error)
                        // a chain's parts, "#CamelCase for screen readers" — the windows' words
                        if (model.composeHints.isNotBlank()) Text(model.composeHints,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (model.composeNewcomers.isNotBlank()) Text(model.composeNewcomers,
                            color = MaterialTheme.colorScheme.error)
                    }
                })
            }
            when (formatPlace) {
                "left", "right" -> Row(Modifier.fillMaxWidth()) {
                    if (formatPlace == "left") formatColumn()
                    textField(Modifier.weight(1f))
                    if (formatPlace == "right") formatColumn()
                }
                "bottom" -> { textField(Modifier.fillMaxWidth()); formatRow() }
                else -> { formatRow(); textField(Modifier.fillMaxWidth()) }
            }
            LaunchedEffect(model.composeText, model.composeCw, model.composeCwOn,
                model.composeVisibility) {
                delay(400)  // as it is typed: asked once the fingers pause
                model.checkCompose()
            }
            // what goes with the words: a warning, pictures, a poll, the language
            var shelvable by remember { mutableStateOf(false) }
            LaunchedEffect(model.editId, model.quoteId, place.replyTo) {
                shelvable = model.shelvable()
                model.countDrafts()
            }
            val chips = buildList<@Composable (Modifier) -> Unit> {
                if (model.editorOn("cw")) add { m -> FilterChip(selected = model.composeCwOn,
                    modifier = m, onClick = { model.composeCwOn = !model.composeCwOn },
                    label = { ChipLabel(stringResource(R.string.cw_add)) }) }
                if (!editing) {
                    // "send later": the server keeps it until then (scheduled_at);
                    // post.schedule = false — no such chip, as the windows have no button
                    if (model.scheduleOn() || model.composeWhen.isNotBlank())
                    add { m -> FilterChip(selected = model.composeWhen.isNotBlank(), modifier = m,
                        onClick = {
                            if (model.composeWhen.isNotBlank()) model.composeWhen = ""
                            else pickWhen(context) { model.composeWhen = it }
                        }, label = {
                            ChipLabel(if (model.composeWhen.isBlank()) stringResource(R.string.send_later)
                                 else "⏰ " + model.composeWhen.replace("T", " "))
                        }) }
                    if (model.editorOn("attach")) add { m -> FilterChip(selected = false,
                        modifier = m,
                        enabled = !model.pollOn && model.attachments.size < model.maxMedia(),
                        onClick = { pick.launch(PickVisualMediaRequest(
                            ActivityResultContracts.PickVisualMedia.ImageAndVideo)) },
                        label = { ChipLabel(stringResource(R.string.attach)) }) }
                    if (model.editorOn("poll")) add { m -> FilterChip(selected = model.pollOn,
                        modifier = m, enabled = model.attachments.isEmpty(),
                        onClick = { model.pollOn = !model.pollOn },
                        label = { ChipLabel(stringResource(R.string.poll)) }) }
                    if (model.languages().isNotEmpty() && model.editorOn("language"))
                        add { m -> LanguagePick(model, m) }
                    // this post's pictures, the settings untouched: with pictures attached
                    if (model.editId == null && model.attachments.any { it.kind == "image" } &&
                        model.pictureMenu().isNotEmpty()) add { m -> PicturesPick(model, m) }
                }
                // my server's own emoji, all of them as pictures: a tap puts ":code: " at
                // the cursor (typing ":" offers them too, in the chips over the keyboard)
                if (model.editorOn("emoji")) add { m -> FilterChip(selected = false,
                    onClick = { emojiOpen = true }, modifier = m,
                    label = { ChipLabel(stringResource(R.string.emoji_pick)) }) }
                // "New draft": this one set aside in Drafts, the editor clean (the core's say)
                if (shelvable && model.editId == null && model.editorOn("more")) add { m ->
                    FilterChip(selected = false, onClick = { model.shelveDraft() }, modifier = m,
                        label = { ChipLabel(stringResource(R.string.draft_shelve)) }) }
                // "Drafts (N)": the ones set aside, right here (they were in the menu only)
                if (model.draftsLabel.isNotBlank() && model.editorOn("more")) add { m ->
                    FilterChip(selected = false, onClick = { model.openPage("drafts") },
                        modifier = m, label = { ChipLabel(model.draftsLabel) }) }
            }
            ChipGrid(chips)
            if (emojiOpen) EmojiSheet(onClose = { emojiOpen = false },
                onSettings = { emojiOpen = false; model.openSettings("emoji") }) { code ->
                val at = field.selection.min
                val pad = if (at > 0 && !field.text[at - 1].isWhitespace()) " " else ""
                val put = "$pad$code "
                val text = field.text.substring(0, at) + put + field.text.substring(field.selection.max)
                field = TextFieldValue(text, TextRange(at + put.length))
                model.composeText = text
                emojiOpen = false
            }
            if (model.uploading > 0) {
                Row(verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                    Text(stringResource(R.string.uploading), style = MaterialTheme.typography.bodySmall)
                }
            }
            model.attachments.forEach { a -> AttachmentRow(model, a, editing) }
            if (model.attachments.isNotEmpty() && !editing) {
                Row(Modifier.fillMaxWidth().heightIn(min = 48.dp)
                    .toggleable(model.composeSensitive, role = Role.Switch) { model.composeSensitive = it },
                    verticalAlignment = Alignment.CenterVertically) {
                    Text(stringResource(R.string.mark_sensitive), Modifier.weight(1f))
                    Switch(checked = model.composeSensitive, onCheckedChange = null)
                }
            }
            if (model.pollOn && !editing) PollEditor(model)
            if (model.composeHint.isNotBlank() && model.editorOn("hints")) Text(model.composeHint,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (model.sending) CircularProgressIndicator()
        }
    }
    model.previewing?.let { pv -> PreviewDialog(model, pv) }
}

/** The post as it will read (the core's preview, Qt's): who sees it, the parts, then
 *  back to the text or send. */
@Composable
private fun PreviewDialog(model: AppModel, pv: org.json.JSONObject) {
    val parts = pv.optJSONArray("parts") ?: org.json.JSONArray()
    androidx.compose.material3.AlertDialog(
        onDismissRequest = { model.previewing = null },
        title = { Text(pv.optString("title")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (pv.optString("head").isNotBlank()) Text(pv.optString("head"),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (pv.optString("cw").isNotBlank()) Text("⚠ " + pv.optString("cw"),
                    fontWeight = FontWeight.Medium)
                for (i in 0 until parts.length()) {
                    if (i > 0) HorizontalDivider()
                    HtmlText(parts.optString(i), onLink = {})
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { model.previewing = null; model.send() }) { Text(pv.optString("send")) }
        },
        dismissButton = {
            TextButton(onClick = { model.previewing = null }) { Text(pv.optString("back")) }
        })
}

/** A date, then a time — the phone's own pickers → "2026-10-26T09:30" (local). */
private fun pickWhen(context: android.content.Context, done: (String) -> Unit) {
    val now = java.util.Calendar.getInstance().apply { add(java.util.Calendar.HOUR_OF_DAY, 1) }
    android.app.DatePickerDialog(context, { _, y, m, d ->
        android.app.TimePickerDialog(context, { _, h, min ->
            done("%04d-%02d-%02dT%02d:%02d".format(y, m + 1, d, h, min))
        }, now.get(java.util.Calendar.HOUR_OF_DAY), 0, true).show()
    }, now.get(java.util.Calendar.YEAR), now.get(java.util.Calendar.MONTH),
        now.get(java.util.Calendar.DAY_OF_MONTH)).show()
}

@Composable
private fun PicturesPick(model: AppModel, chipModifier: Modifier = Modifier) {
    var open by remember { mutableStateOf(false) }
    var asking by remember { mutableStateOf(false) }
    Box(chipModifier) {
        FilterChip(selected = model.composePictures.isNotBlank(), onClick = { open = true },
            modifier = Modifier.fillMaxWidth(), label = { ChipLabel(model.picturesWords()) })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            model.pictureMenu().forEach { (choice, words) ->
                DropdownMenuItem(text = { Text(words) },
                    onClick = { open = false; model.setPictures(choice) })
            }
            model.picturesOwnWords()?.let { words ->
                DropdownMenuItem(text = { Text(words) }, onClick = { open = false; asking = true })
            }
        }
    }
    if (asking) {
        var text by remember { mutableStateOf(model.composePictures) }
        androidx.compose.material3.AlertDialog(onDismissRequest = { asking = false },
            title = { Text(model.picturesOwnWords()?.trimEnd('…') ?: "") },
            text = {
                OutlinedTextField(value = text, onValueChange = { text = it }, singleLine = true,
                    supportingText = { Text(model.picturesQuestion()) })
            },
            confirmButton = {
                TextButton(onClick = { asking = false; model.ownPictures(text) }) {
                    Text(stringResource(android.R.string.ok)) }
            },
            dismissButton = {
                TextButton(onClick = { asking = false }) { Text(stringResource(R.string.cancel)) }
            })
    }
}

@Composable
private fun LanguagePick(model: AppModel, chipModifier: Modifier = Modifier) {
    var open by remember { mutableStateOf(false) }
    val langs = model.languages()
    if (langs.isEmpty()) return
    var asking by remember { mutableStateOf(false) }
    // the row's share (weight) goes on the Box, the Row's child: on the chip inside it
    // counted for nothing, the language took the whole row and squeezed "Poll" and
    // "☺ Emoji" beside it to nothing — the emoji were nowhere to be found (19.11)
    Box(chipModifier) {
        FilterChip(selected = model.composeLang.isNotBlank(), onClick = { open = true },
            modifier = Modifier.fillMaxWidth(),
            label = { ChipLabel(langs.firstOrNull { it.first == model.composeLang }?.second
                ?: model.composeLang.ifBlank { stringResource(R.string.language) }) })
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            langs.forEach { (code, words) ->
                DropdownMenuItem(text = { Text(words) },
                    onClick = { open = false; model.composeLang = code })
            }
            // "Another language…": a code typed, kept on the list from then on
            model.otherLanguageWords()?.let { words ->
                DropdownMenuItem(text = { Text(words) }, onClick = { open = false; asking = true })
            }
        }
    }
    if (asking) {
        var code by remember { mutableStateOf("") }
        androidx.compose.material3.AlertDialog(onDismissRequest = { asking = false },
            title = { Text(stringResource(R.string.lang_other_title)) },
            text = {
                OutlinedTextField(value = code, onValueChange = { code = it.lowercase() },
                    singleLine = true, label = { Text(stringResource(R.string.lang_other_ask)) })
            },
            confirmButton = {
                TextButton(onClick = { asking = false; model.addLanguage(code) },
                    enabled = code.isNotBlank()) { Text(stringResource(android.R.string.ok)) }
            },
            dismissButton = {
                TextButton(onClick = { asking = false }) { Text(stringResource(R.string.cancel)) }
            })
    }
}

@Composable
private fun AttachmentRow(model: AppModel, a: Attachment, editing: Boolean) {
    val pickCover = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) model.setCover(a, uri)
    }
    val moving = a.kind == "video" || a.kind == "audio"
    var pictureEditor by remember(a.token) { mutableStateOf(false) }
    if (pictureEditor) PictureEditor(model, a) { pictureEditor = false }
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
        // a picture: a tap says where its previews centre on (the focus point)
        Box(Modifier.size(96.dp).clip(corners(8.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant)
            .then(if (moving) Modifier else Modifier.pointerInput(a.token, a.id) {
                detectTapGestures { pos ->
                    val x = (pos.x / size.width) * 2f - 1f
                    val y = 1f - (pos.y / size.height) * 2f
                    model.setFocus(a, x.coerceIn(-1f, 1f), y.coerceIn(-1f, 1f))
                }
            }), contentAlignment = Alignment.Center) {
            val shown = a.coverPreview.ifBlank { a.preview }
            if (shown.isNotBlank()) {
                AsyncImage(model = shown, contentDescription = a.alt.ifBlank { null },
                    contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize())
            }
            if (moving) Text("▶", color = MaterialTheme.colorScheme.onSurface)
            a.focus?.let { (fx, fy) ->
                BoxWithConstraints(Modifier.fillMaxSize()) {
                    Box(Modifier.offset(x = maxWidth * ((fx + 1f) / 2f) - 6.dp,
                        y = maxHeight * ((1f - fy) / 2f) - 6.dp).size(12.dp).clip(CircleShape)
                        .background(MaterialTheme.colorScheme.primary))
                }
            }
        }
        Column(Modifier.weight(1f)) {
            OutlinedTextField(value = a.alt, onValueChange = { model.describe(a, it) },
                label = { Text(stringResource(R.string.alt_label)) }, minLines = 2,
                modifier = Modifier.fillMaxWidth())
            Row {
                if (moving && !editing) TextButton(onClick = {
                    pickCover.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                }) { Text(stringResource(if (a.cover.isBlank()) R.string.cover else R.string.cover_set)) }
                if (!editing) TextButton(onClick = { model.detach(a) }) { Text(stringResource(R.string.detach)) }
                // "Edit the picture…": crop, turn, lighter, marks (common/imageedit draws)
                if (!editing && model.imageEditable(a)) TextButton(onClick = { pictureEditor = true }) {
                    Text(model.imageWord("img_edit"))
                }
            }
            if (!moving) Text(stringResource(R.string.focus_tip), style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun PollEditor(model: AppModel) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        model.pollOptions.forEachIndexed { i, text ->
            OutlinedTextField(value = text, singleLine = true,
                onValueChange = { v -> model.pollOptions = model.pollOptions.toMutableList().also { it[i] = v } },
                label = { Text(stringResource(R.string.poll_option, i + 1)) },
                modifier = Modifier.fillMaxWidth())
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (model.pollOptions.size < model.maxOptions()) {
                TextButton(onClick = { model.pollOptions = model.pollOptions + "" }) {
                    Text(stringResource(R.string.poll_add))
                }
            }
            if (model.pollOptions.size > 2) {
                TextButton(onClick = { model.pollOptions = model.pollOptions.dropLast(1) }) {
                    Text(stringResource(R.string.poll_remove))
                }
            }
        }
        Row(Modifier.fillMaxWidth().heightIn(min = 48.dp)
            .toggleable(model.pollMultiple, role = Role.Switch) { model.pollMultiple = it },
            verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.poll_multiple), Modifier.weight(1f))
            Switch(checked = model.pollMultiple, onCheckedChange = null)
        }
        Row(Modifier.horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            model.pollLengths().forEach { (secs, words) ->
                FilterChip(selected = model.pollExpires == secs, onClick = { model.pollExpires = secs },
                    label = { Text(words) })
            }
        }
    }
}

// ---- the config file, edited here --------------------------------------------------------

@Composable
private fun ConfigPlace(model: AppModel, snack: SnackbarHostState) {
    PlaceScaffold(stringResource(R.string.config), model, snack, actions = {
        IconButton(onClick = { model.saveConfig() }, enabled = !model.saving) {
            Icon(Icons.Filled.Check, stringResource(R.string.save))
        }
    }) { mod ->
        Column(mod.padding(8.dp).imePadding()) {
            model.configError?.let {
                Text(it, color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(8.dp))
            }
            OutlinedTextField(value = model.configText, onValueChange = { model.configText = it },
                modifier = Modifier.fillMaxWidth().weight(1f),
                textStyle = TextStyle(fontFamily = FontFamily.Monospace,
                    fontSize = MaterialTheme.typography.bodySmall.fontSize))
        }
    }
}



/** A chip's words, centred, one line. */
@Composable
private fun ChipLabel(text: String) {
    Text(text, maxLines = 1, overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center,
        modifier = Modifier.fillMaxWidth())
}

/** The editor's chips as a grid of equal buttons: 3 to a row, 2 on a narrow screen. */
@Composable
private fun ChipGrid(chips: List<@Composable (Modifier) -> Unit>) {
    androidx.compose.foundation.layout.BoxWithConstraints(Modifier.fillMaxWidth()) {
        // (big letters count as a narrower screen: at 150 % three in a row cut their words)
        val cols = if (maxWidth / LocalDensity.current.fontScale < 340.dp) 2 else 3
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            chips.chunked(cols).forEach { row ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { chip -> chip(Modifier.weight(1f)) }
                    repeat(cols - row.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
}

/** The editor's picker, two tabs: the standard emoji by group (bridge.emoji_list(words):
 *  the core ranks what a search finds) and my server's own (a filter over their codes).
 *  A tap gives what goes at the cursor: the char, or ":code:". */
@OptIn(ExperimentalMaterial3Api::class, androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
private fun EmojiSheet(onClose: () -> Unit, onSettings: () -> Unit, onPick: (String) -> Unit) {
    var items by remember { mutableStateOf<List<Pair<String, String>>?>(null) }
    var standard by remember { mutableStateOf<List<Pair<String, List<Pair<String, String>>>>?>(null) }
    var error by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var tab by remember { mutableStateOf(0) }
    LaunchedEffect(Unit) {
        val got = Core.emojiList()
        val failed = Core.failed(got)
        if (failed != null) { error = failed; items = emptyList(); standard = emptyList(); return@LaunchedEffect }
        val arr = got.optJSONArray("items") ?: org.json.JSONArray()
        items = (0 until arr.length()).map { arr.getJSONObject(it) }
            .map { it.optString("code") to it.optString("url") }
        standard = parseStandard(got)
    }
    // the search is the core's for the standard tab: asked once the fingers pause
    LaunchedEffect(query) {
        if (standard == null) return@LaunchedEffect
        delay(250)
        val got = Core.emojiList(query.trim())
        if (Core.failed(got) == null) standard = parseStandard(got)
    }
    val glyph = with(androidx.compose.ui.platform.LocalDensity.current) { 28.dp.toSp() }
    androidx.compose.material3.ModalBottomSheet(onDismissRequest = onClose) {
        Column(Modifier.padding(horizontal = 16.dp).fillMaxWidth().heightIn(min = 240.dp, max = 520.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(value = query, onValueChange = { query = it }, singleLine = true,
                label = { Text(stringResource(R.string.emoji_search)) }, modifier = Modifier.fillMaxWidth())
            // the emoji's options, at hand where emoji are picked: nobody found them (19.11)
            TextButton(onClick = onSettings) { Text(stringResource(R.string.emoji_settings)) }
            // a search with nothing found keeps both tabs: only an empty standard set drops one
            val noStandard = standard != null && standard!!.isEmpty() && query.isBlank()
            val shownTabs = if (noStandard) listOf(1) else listOf(0, 1)
            val current = if (shownTabs.size == 1) 1 else tab
            if (shownTabs.size > 1) androidx.compose.material3.TabRow(selectedTabIndex = tab) {
                shownTabs.forEach { t ->
                    androidx.compose.material3.Tab(selected = tab == t, onClick = { tab = t },
                        text = { Text(stringResource(if (t == 0) R.string.emoji_tab_standard
                            else R.string.emoji_tab_server)) })
                }
            }
            if (current == 0) {
                val groups = standard
                when {
                    groups == null -> CircularProgressIndicator()
                    groups.isEmpty() -> Text(stringResource(R.string.emoji_none))
                    else -> androidx.compose.foundation.lazy.LazyColumn {
                        groups.forEach { (title, chars) ->
                            if (title.isNotBlank()) item {
                                Text(title, style = MaterialTheme.typography.labelLarge,
                                    color = MaterialTheme.colorScheme.primary,
                                    modifier = Modifier.padding(top = 8.dp, bottom = 4.dp))
                            }
                            item {
                                FlowRow {
                                    chars.forEach { (ch, name) ->
                                        Box(Modifier.size(48.dp).clickable { onPick(ch) }
                                            .semantics { contentDescription = name },
                                            contentAlignment = Alignment.Center) {
                                            // in dp, not sp: a bigger system font cut
                                            // the emoji at the cell's sides (19.11)
                                            Text(ch, fontSize = glyph, maxLines = 1,
                                                softWrap = false)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            } else {
                val want = query.trim().trim(':')
                val shown = items?.filter { want.isEmpty() || it.first.contains(want, ignoreCase = true) }
                when {
                    shown == null -> CircularProgressIndicator()
                    error.isNotBlank() -> Text(error)
                    shown.isEmpty() -> Text(stringResource(
                        if (items.isNullOrEmpty()) R.string.emoji_server_none else R.string.emoji_none))
                    else -> androidx.compose.foundation.lazy.grid.LazyVerticalGrid(
                        androidx.compose.foundation.lazy.grid.GridCells.Adaptive(52.dp)) {
                        items(shown.size, key = { shown[it].first }) { i ->
                            val (code, url) = shown[i]
                            Box(Modifier.size(52.dp).clickable { onPick(":$code:") }
                                .semantics { contentDescription = ":$code:" },
                                contentAlignment = Alignment.Center) {
                                AsyncImage(model = url, contentDescription = null, modifier = Modifier.size(36.dp))
                            }
                        }
                    }
                }
            }
        }
    }
}

/** emoji_list's "standard": [{title, items: [{char, code, name}]}] → (title, [(char, name)]). */
private fun parseStandard(got: org.json.JSONObject): List<Pair<String, List<Pair<String, String>>>> {
    val groups = got.optJSONArray("standard") ?: return emptyList()
    return (0 until groups.length()).map { groups.getJSONObject(it) }.map { g ->
        val arr = g.optJSONArray("items") ?: org.json.JSONArray()
        g.optString("title") to (0 until arr.length()).map { arr.getJSONObject(it) }
            .map { it.optString("char") to it.optString("name") }
    }.filter { it.second.isNotEmpty() }
}
