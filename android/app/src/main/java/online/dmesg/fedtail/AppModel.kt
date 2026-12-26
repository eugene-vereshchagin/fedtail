package online.dmesg.fedtail

import android.app.Application
import android.os.SystemClock
import android.util.Log
import android.app.LocaleManager
import android.content.ClipData
import android.content.ClipboardManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.Uri
import android.os.Build
import android.os.LocaleList
import android.webkit.MimeTypeMap
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.withContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Locale

sealed interface Screen {
    data object Starting : Screen
    data class Failed(val text: String) : Screen
    data object Login : Screen
    data object Main : Screen
}

/** What stands over the lanes: a thread, the editor, pictures, the config. Back closes it. */
sealed interface Place {
    data class Thread(val focus: String) : Place
    /** init: what the core put in the editor (an edit of my post, a quote, a text). */
    data class Compose(val replyTo: PostItem?, val init: JSONObject? = null) : Place
    /** Any place of the windows' ≡ menu (common/places.py): search, lists, the server… */
    data class Page(val name: String, val arg: String = "", val tab: String = "",
                    val cursor: String = "") : Place
    /** Someone's profile; show: posts | all | media (null — feed.profile_show). */
    data class Profile(val id: String, val show: String? = null) : Place
    /** The places, as the windows' ≡ menu lists them. */
    data object Menu : Place
    data class Media(val items: List<MediaItem>, val index: Int) : Place
    /** A text file attached to a post, read here (TextFileScreen). */
    data class TextFile(val name: String, val url: String) : Place
    data object Settings : Place
    data object SelfCheck : Place
    data object Config : Place
}

/** One option of the settings page — the desktop's settings window's (common/settings.py):
 *  kind bool | int | text | choice | checks | list; value, dflt and each choice's value as
 *  JSON text ("\"tiles\"", "true", "[\"home\"]"), to compare and to write back. */
data class Setting(
    val section: String, val key: String, val kind: String, val title: String,
    val about: String, val value: String, val dflt: String,
    val choices: List<Pair<String, String>>, val changed: Boolean, val group: String,
)

data class SettingsChapter(val title: String, val options: List<Setting>,
                           val looks: Boolean = false)

data class LaneItem(val name: String, val title: String, val unread: Int, val group: String?)

/** The overview's row: a lane, its count, who and what its first unread post is. */
data class HubLane(
    val name: String, val title: String, val unread: Int, val peek: String,
    val capped: Boolean = false, // as many unread as the lane holds: maybe more past them
    val fresh: Int = 0, // of them, what the last update brought ("of them new 56")
    val pos: Int = 0, // where the set (lanes.preset) puts it: the sidebar's order
    val group: String = "", // the set's section it stands under ("Timelines", "Personal"…)
    val counted: Boolean = true, // ui.sidebar_parts lists "counts": the number is drawn
) {
    /** The count as shown: "300+" when there may be more than the lane holds; none when
     *  ui.sidebar_parts leaves "counts" out. */
    val count: String get() = if (!counted) "" else if (capped) "$unread+" else "$unread"
}

/** One of the server's announcements for the strip (bridge.announcements). */
data class Announce(
    val id: String, val head: String, val text: String,
    val reactions: List<Triple<String, Int, Boolean>>, // (emoji, count, mine)
)

/** kind: you | reading | lists | browse (bridge.hub) */
data class HubSection(val kind: String, val lanes: List<HubLane>)

/** A lane in the strip over a lane (common/sidebar.strip): main — your tiles / the set's
 *  lanes with a picture of their own, before the line; icon — iconpack's name, "" — none. */
data class StripLane(val name: String, val icon: String, val main: Boolean)

/** A section of the overview as the sidebar has it (common/sidebar.overview): its title,
 *  its lanes in order, tiles or rows (phone.overview). */
data class OverviewSection(val key: String, val title: String, val names: List<String>,
                           val tiles: Boolean)

data class MediaItem(
    val kind: String, val preview: String, val url: String, val alt: String,
    val w: Int, val h: Int,
    val file: String = "",          // a file (no picture, video, sound): "📄 notes.txt"
    val fileText: Boolean = false,  // …a text one, read here (Place.TextFile)
    val index: Int = 0,             // its place among the post's attachments (the core's)
    val elsewhere: String = "",     // the same picture on its author's server: my server lost it
    val focusX: Float = 0f, val focusY: Float = 0f, // the author's focus point, -1…1 (y up)
    val far: String = "",           // my server didn't fetch it (too big): the core's words
)

/** A button of a place (common/places.py Btn): act = [place, key, data]. */
data class PlaceButton(val label: String, val act: List<String>, val primary: Boolean, val tip: String)

/** An event's row in any lane that takes events (common/activity.EventParts, web lane
 *  "events": the windows' row): every action is a fedtail: link, done as a card's links. */
data class EventItem(
    val kind: String,
    val people: List<Pair<String, String>>,   // (name, fedtail:account/<id>)
    val more: String,                         // "and 5 more"
    val what: String, val whenText: String,
    val notice: String,                       // the server's own notice, or ""
    val post: String, val postLink: String,   // «the post it is about», fedtail:thread/<id>
    val hide: String, val hideTip: String,    // × — fedtail:eventhide/<ids>
    val answers: List<Pair<String, String>>,  // a request's (yes link, no link)
    val answerWords: List<Pair<String, String>>, // (words, tip) of yes, of no
    val tip: String,
    val peopleHtml: List<String> = emptyList(),   // each name with its :emoji: (people_html)
)

/** A piece of a post's text as its author laid it out (feed.inline_images; the post's JSON
 *  "blocks"): a stretch of text (html), or a picture (index: its place among the post's
 *  media, -1 — a picture of the author's server only, src). */
data class PostBlock(
    val kind: String, val html: String = "", val index: Int = -1, val src: String = "",
    val alt: String = "", val link: String = "",
)

data class LinkCard(
    val url: String, val title: String, val provider: String, val image: String,
    val description: String = "",
)

/** The list with each post that didn't change as the very object it was: a round brings the
 *  whole lane, and a card whose post is the same object isn't drawn again. */
internal fun sameAsBefore(had: List<PostItem>, now: List<PostItem>): List<PostItem> {
    if (had.isEmpty()) return now
    val old = had.associateBy { it.key }
    return now.map { p -> old[p.key]?.takeIf { it == p } ?: p }
}

/** The lane as it came, with what was done on screen while it was on its way: a card read is
 *  read, one liked or shared as it stands (had: the cards without that — when it was asked,
 *  or as another load brought them since). */
internal fun withMeanwhile(had: List<PostItem>, shown: List<PostItem>,
                           came: List<PostItem>): List<PostItem> {
    if (shown === had) return came
    val old = had.associateBy { it.key }
    val done = shown.filter { s -> old[s.key].let { it != null && it !== s && it != s } }
        .associateBy { it.key }
    if (done.isEmpty()) return came
    return came.map { p ->
        val s = done[p.key] ?: return@map p
        val was = old.getValue(p.key)
        if (s == was.copy(unread = s.unread)) p.copy(unread = s.unread && p.unread)
        else p.copy(unread = s.unread && p.unread, liked = s.liked, likes = s.likes,
            shared = s.shared, shares = s.shares, bookmarked = s.bookmarked,
            dislikes = s.dislikes, disliked = s.disliked)
    }
}

/** The loads of the open lane on their way, several at times: which is the newest, and what
 *  the reader did on screen meanwhile (the main thread's only). */
internal class LaneLoads {
    private var asked = 0     // the turn of the last asked for…
    private var shown = 0     // …and of the one on screen
    private var underWay = 0
    // the cards without the reader's doing: as they were when the lane was asked for, then
    // as a load brought them
    private var base = emptyList<PostItem>()

    fun begin(onScreen: List<PostItem>): Int {
        if (underWay++ == 0) base = onScreen
        return ++asked
    }

    /** The cards to show; null: asked before the ones on screen, older (an opening — not
     *  keep — is always taken: it says where reading starts). */
    fun take(turn: Int, keep: Boolean, onScreen: List<PostItem>,
             came: List<PostItem>): List<PostItem>? {
        if (keep && turn < shown) return null
        shown = maxOf(shown, turn)
        return (if (keep) withMeanwhile(base, onScreen, came) else came).also { base = came }
    }

    /** However it went: taken, failed, the reader gone to another lane. */
    fun end() { underWay -= 1 }
}

data class PostItem(
    val key: String, val id: String, val sid: String, val alias: String, val name: String,
    // where its thread opens: "post" / "first_unread" (CardSpec.open_at)
    val handle: String, val avatar: String, val created: String, val text: String,
    val warning: String, val sensitive: Boolean, val media: List<MediaItem>,
    val card: LinkCard?, val poll: String, val html: String, val url: String,
    val shared: Boolean, val bookmarked: Boolean,
    val unread: Boolean, val sharedBy: String, val contextHandle: String,
    val contextText: String, val replies: Int, val shares: Int, val likes: Int,
    val liked: Boolean, val number: Int?, val depth: Int,
    val dislikes: Int = 0,           // Friendica's 👎: the count, and did I (the button is there
    val disliked: Boolean = false,   // only when p.buttons says "dislike": the core decides)
    val title: String = "",          // a post's title (Friendica): the bold line over its text
    val branch: List<String> = emptyList(),      // a top comment's branch in a thread: the ids under it
    val indent: Int = 0,                         // how far in it is drawn: the model's, as everywhere
    val accountId: String = "",
    val pollOptions: List<String> = emptyList(), // a poll's options, to vote on
    val pollMultiple: Boolean = false,
    val pollOpen: Boolean = false,               // not voted, not over, not mine: votable
    val pollShares: List<Int> = emptyList(),     // each option's share, % (results as bars)
    val pollMine: Set<Int> = emptySet(),         // the options I voted for
    val pollSummary: String = "",                // how many people, until when
    val own: Boolean = false,
    val edited: Boolean = false,
    val quoteId: String = "",        // the post it quotes, or a note why it can't be shown
    val quoteWho: String = "",
    val quoteWhoHtml: String = "",   // the quoted author's name with its :emoji:
    val quoteText: String = "",
    val nameHtml: String = "",       // the name with its :emoji: as pictures (if any)
    val openAt: String = "post",
    val nameColor: String = "",      // people.nick_colors: my colour for their name
    val labels: String = "",         // the windows' marks: "old, 40 days", "bot", edited…
    val reactions: String = "",      // "👍 3 :blobcat: 2"
    val via: String = "",            // all accounts in one: which of mine got it
    val viaColor: String = "",       // …in that account's colour (ui.account_colors)
    // the windows' lines around a card (common/cardtext.py), each (words, fedtail: link):
    val newcomer: Pair<String, String>? = null,     // "👤 New in this private talk: @eve"
    val threadNews: Pair<String, String>? = null,   // "🔔 3 new in the thread"
    val myReplies: List<Pair<String, String>> = emptyList(),  // "↳ you replied …"
    val visibility: String = "",     // public | unlisted | private | direct
    val lanePrivate: Boolean = false, // a lane of private messages only: none marked out
    val canBoost: Boolean = true,    // the core's word (common/actions.can_boost)
    val fresh: Boolean = false,      // a thread's comment new as it opened: lit till it closes
    // "in reply to /12": the comment it answers, its id and the words (threads.reply_to_number)
    val answersId: String = "", val answersWords: String = "", val answersNumber: Int = 0,
    val numberAlias: Boolean = false,  // its #id (a3f/13) said by its number alone
    // the buttons under it, in order: the core's word (common/actions.button_words — the
    // lane's own `buttons`, else by what the post is)
    val buttons: List<String> = listOf("reply", "like", "boost", "bookmark"),
    val chars: String = "",          // card.char_count: "312 chars" on the left; "" — off
    val foldHtml: String = "",       // feed.fold_chars: a long post's beginning; "" — whole
    val foldLabel: String = "",      // its button: "Show all · 2345 chars"
    val meta: List<Pair<String, String>> = emptyList(),  // the marks with their links (time, edits)
    val foldedBy: String = "",       // "Folded by the filter «x»": a server filter's "warn"
    val quoteLine: Pair<String, String>? = null,  // the quote as one line; null — none shown
    val quoteInner: Pair<String, String>? = null, // the quote quotes too: "❝ quotes …", its link
    val conversation: Pair<String, String>? = null,  // "14 comments · 1 new · bob: “…”"
    val boosted: Pair<String, String>? = null,  // "♻ boosted by X · 14:02" → their profile
    val boostedHtml: String = "",               // the same with X's :emoji: (boosted_html)
    val contextLine: Pair<String, String>? = null,  // the parent's line when it isn't here yet
    val quoteOff: Boolean = false,   // the card's words leave the quote out (feed.quotes = "off")
    // not a post but an event's row of the lane (likes, follows, a follow request…): its
    // key "event:<id>" — seen on screen as a post is (Core.read)
    val event: EventItem? = null,
    val blocks: List<PostBlock> = emptyList(),  // the text with its pictures in their places; none — the grid
) {
    /** The poll of a fresher copy of the post — all of it: a vote left the shares, my ✓
     *  and the count of the voters as they had been. */
    fun withPollOf(now: PostItem) = copy(poll = now.poll, pollOpen = now.pollOpen,
        pollOptions = now.pollOptions, pollMultiple = now.pollMultiple,
        pollShares = now.pollShares, pollMine = now.pollMine, pollSummary = now.pollSummary)
}

/** A lane's switches from its header (common/lane.py, the windows' and the page's). */
data class LaneSwitches(
    val info: String,                                   // why it is empty / what it holds
    val filters: List<Triple<String, String, String>>,  // (key, words, tip)
    val filter: String,
    val convOffered: Boolean, val convOn: Boolean, val convWords: List<String>,
    val mediaActive: Boolean, val mediaLabel: String, val mediaAll: String,
    val media: List<Triple<String, String, Boolean>>,   // (kind, words, on)
    val clear: Pair<String, String>? = null,            // a lane of events only: (words, tip)
    val write: Boolean = true,                          // ✎ here: a lane of posts (the core's)
)

/** A question the core asked, to answer in a dialog. */
sealed interface Asking {
    /** "Sure?" — yes runs again confirmed. */
    data class Confirm(val text: String, val yes: () -> Unit, val title: String = "",
                       val yesLabel: String = "", val noLabel: String = "",
                       val no: () -> Unit = {}) : Asking
    /** One of a few answers, maybe a box to tick (how long a mute lasts…). */
    data class Choose(val title: String, val text: String, val options: List<Pair<String, String>>,
                      val check: String, val pick: (String, Boolean) -> Unit) : Asking
    /** A line to type (a list's new name, a note…). */
    data class Text(val title: String, val question: String, val text: String,
                    val done: (String) -> Unit) : Asking
}

data class AccountItem(val id: String, val handle: String, val name: String, val avatar: String)

/** A form's field (common/places.py Field): kind line | text | check | choice | checks | file. */
data class PageField(val name: String, val label: String, val kind: String, val value: Any?,
                     val choices: List<Pair<String, String>>, val tip: String,
                     val scan: Boolean = false, // a QR code may fill it: "Scan" beside it
                     val folder: Boolean = false) // a folder's place: "Choose a folder" beside it

/** A place's row: kind item | post | account | tag | text | heading | html; qr — a QR code's
 *  rows of "1"/"0" (common/qr.rows) to draw, dark on white. */
data class PageRow(val kind: String, val title: String, val line: String, val key: String,
                   val buttons: List<PlaceButton>, val post: PostItem?, val account: AccountItem?,
                   val html: String, val qr: List<String> = emptyList())

/** A place as the windows draw it: the hint, the tabs, the rows, the form and its button. */
data class PageView(
    val name: String, val title: String, val arg: String, val hint: String,
    val tabs: List<Pair<String, String>>, val tab: String, val rows: List<PageRow>,
    val form: List<PageField>, val submit: PlaceButton?, val more: PlaceButton?, val empty: String,
)

/** "Often writes about: #a, #b", "Recommends: @x": tags and people open here. */
data class FeaturedLine(val title: String, val text: String, val tags: List<String>,
                        val people: List<AccountItem>)

/** "More" under a profile's posts: my server's next page (cursor ""), then theirs. */
data class OlderOffer(val label: String, val cursor: String)

data class ProfileButton(val key: String, val label: String, val tip: String, val primary: Boolean)

/** Someone's profile: the web page's (common/profile.py), with their posts. */
data class ProfileView(
    val account: AccountItem, val note: String, val header: String, val counts: String,
    val fields: List<Triple<String, String, Boolean>>, val own: Boolean, val meta: List<String>,
    val noteLine: String, val actions: List<ProfileButton>,
    val shows: List<Triple<String, String, Boolean>>, val showTip: String,
    val posts: List<PostItem>,
    val pinned: Set<String> = emptySet(),          // keys of the pinned posts on top
    val featured: List<FeaturedLine> = emptyList(),
    val familiar: String = "",
    val moved: Pair<String, AccountItem>? = null,  // "moved to @new", and who
    val movedOpen: String = "",
    val older: OlderOffer? = null,
    val maxId: String = "",
    val loadingMore: Boolean = false,
)

/** An attachment in the editor: uploaded (token) or one of my post's (id, when editing). */
data class Attachment(val token: String, val name: String, val kind: String,
                      val alt: String = "", val id: String = "", val preview: String = "",
                      val focus: Pair<Float, Float>? = null, // -1…1 each, y up (previews' centre)
                      val cover: String = "",                 // a video's or sound's picture (token)
                      val coverPreview: String = "")

/** What the screens show and what they ask of the core; lives as long as the app's task. */
class AppModel(app: Application) : AndroidViewModel(app) {
    var screen by mutableStateOf<Screen>(Screen.Starting)
    var demo by mutableStateOf(false)
    var handle by mutableStateOf("")
    var myAvatar by mutableStateOf("")  // my account's picture: the home screen's corner
    var myId by mutableStateOf("")  // my account's id: "My profile" (the windows' ≡ item)
    var newestFirst by mutableStateOf(false)
    var markOnScroll by mutableStateOf(true)
    var dwellMs by mutableStateOf(350L)  // read.dwell_ms: the list stands still this long
    var mediaLook by mutableStateOf(MediaLook()) // ui.media_grid, alt_text, gifv, image_viewer
    // a private message among posts: the core's "frame", "fill", "badge" or "none"
    // (ui.direct_highlight, the theme's shape.direct)
    var directMark by mutableStateOf("frame")
    var defaultVisibility by mutableStateOf("followers")
    var hideSensitive by mutableStateOf(true)
    var prefetch by mutableStateOf("previews") // feed.prefetch: pictures fetched ahead
    var expandCw by mutableStateOf(false) // config.expand_cw: ui.expand_cw, or ui.arts_mode
    var commandLine by mutableStateOf(false)
    var postMore by mutableStateOf(true)    // ui.post_buttons lists "more": the ⋮ by a card
    var postCounts by mutableStateOf(true)  // ui.post_counts: the numbers by the buttons
    // ui.post_parts: the parts of a card drawn (avatar, handle, time, unread, alias, via)
    var postParts by mutableStateOf(setOf("avatar", "handle", "time", "unread", "alias", "via"))
    // ui.lane_tools: what stands over a lane and at its end; ui.sidebar_parts: the overview's own
    var laneTools by mutableStateOf(setOf("info", "filters", "conversations", "media", "to_new",
        "read_all", "clear", "refresh", "older"))
    var sidebarParts by mutableStateOf(setOf("account", "write", "search", "wide", "columns", "counts"))
    var overview by mutableStateOf("lanes") // phone.overview: lanes | all | list
    var layoutPref by mutableStateOf("auto") // phone.layout: auto | one | two | three
    var toNewBottom by mutableStateOf(true) // phone.to_new: the "↓ N" button by the thumb
    var holdSelects by mutableStateOf(true) // phone.hold_text: a long press selects a post's words
    var columns = 1                          // what the screen fits now (Screens.kt says)
    private var startLane: String? = null

    var lanes by mutableStateOf(listOf<LaneItem>())
    var hub by mutableStateOf(listOf<HubSection>())
    var hubOrder by mutableStateOf(listOf<String>()) // lanes with news, in reading order
    var hubUnread by mutableStateOf(0)
    var hubSlow by mutableStateOf("") // slow mode on: "slow · next at 14:30"
    var busy by mutableStateOf(false)  // a poll round on: the empty lane's opossum swings
    var hubWithNews by mutableStateOf(0)
    var hubPinned by mutableStateOf(listOf<String>()) // phone.pinned, as lanes here
    var strip by mutableStateOf(listOf<StripLane>()) // the strip over a lane: the core's rule
    var stripOff by mutableStateOf(false)   // phone.lane_strip = "off": no strip over a lane
    var threadReplyBar by mutableStateOf(true) // phone.thread_reply_bar: "Reply in thread" bar
    var stripIcons by mutableStateOf(true)  // phone.lane_strip = "icons": the main ones so
    var offline by mutableStateOf(false)    // no network: said in the lane's line and pill

    var current by mutableStateOf<String?>(null) // null: the overview of lanes
    var title by mutableStateOf("")
    var posts by mutableStateOf(listOf<PostItem>())
    var divider by mutableStateOf<Pair<String, String>?>(null) // (post key, "new below · N")
    var startKey by mutableStateOf<String?>(null) // the card a lane opened anew stands on
    var startBottom by mutableStateOf(false) // …at the screen's bottom (the card read last)
    var holding = false // the place a lane opened on still held (holdPlace): not said yet
    var holdBreaks = 0  // "to the new" pressed: the place held lets go (holdPlace's stop)
    var opening by mutableStateOf(0) // grows each time a lane opens anew: the list re-aims
    var aimed = 0                     // the opening the list last aimed at
    var refreshing by mutableStateOf(false) // asked by ⟳: a thin bar under the title
    var pulling by mutableStateOf(false)    // asked by pulling the list down
    var message by mutableStateOf<String?>(null)
    /** Said under the opossum while starting: the server not answering, tried again. */
    var startingNote by mutableStateOf("")
    /** What the start waits for now (bridge.stage: the server, the lanes' round "3 of
     *  12"); "" — the plain words, before the core can say. */
    var startingStage by mutableStateOf("")

    /** The starting screen's words kept current while it shows (13.12: one "loading the
     *  lanes…" stood over the whole start). */
    private fun watchStage() = viewModelScope.launch {
        while (isActive && screen == Screen.Starting) {
            Core.stage().optString("text").let { if (it.isNotBlank()) startingStage = it }
            delay(400)
        }
        startingStage = ""
    }

    private var stack by mutableStateOf(listOf<Place>())
    var places: List<Place>
        get() = stack
        set(v) {
            stack = v
            scrolls.keys.retainAll(v.toSet())  // a place gone: where it stood goes too
        }
    val place: Place? get() = places.lastOrNull()

    /** Where each place in the stack stands scrolled, kept here rather than in the
     *  screen: a place under another isn't drawn, and its own state went with it — back
     *  from a profile opened from someone's followers, the list stood at its top again
     *  (a tester, 103). Kept while the place is in the stack. */
    private val scrolls = mutableMapOf<Place, LazyListState>()
    fun scrollOf(p: Place): LazyListState = scrolls.getOrPut(p) { LazyListState() }

    var threadPosts by mutableStateOf(listOf<PostItem>())
    // the windows' head over a thread: {title, info ("12 answers · #k7q"), via, subscribed,
    // sub, sub_tip} (web/server.py thread_head)
    var threadHead by mutableStateOf<JSONObject?>(null)
    // threads.thread_progress: "⇣ fetching replies: 3 of 12" — "" when nothing goes on
    var threadProgress by mutableStateOf("")
    private var progressWatch: Job? = null
    var threadOpening by mutableStateOf(0) // grows when the thread should be aimed anew
    var threadAimed = 0                    // the opening the thread list last aimed at
    var threadGoTo by mutableStateOf<String?>(null)  // "in reply to /12" tapped: go there
    var threadAimAt: String? = null        // where to stand then: a reply just sent

    var composeText by mutableStateOf("")
    // where the cursor starts in it (a reply's: after the mention, before the copy); -1: the end
    var composeCursor by mutableStateOf(-1)
    var composeVisibility by mutableStateOf<String?>(null) // null: the core decides (a reply)
    var sending by mutableStateOf(false)

    var cmdText by mutableStateOf("")
    var cmdHint by mutableStateOf("")
    var cmdConfirm by mutableStateOf<String?>(null) // "delete this?" — asked before doing
    var cmdBusy by mutableStateOf(false)
    var cmdHistory by mutableStateOf(listOf<String>()) // the lines run before, newest first

    /** The two levels of the page (common/settings.py levels): "Main" — the sets of lanes,
     *  the looks and the options most people want; "Advanced" — the rest. */
    var settingsMain by mutableStateOf(listOf<SettingsChapter>())
    var settingsAdvanced by mutableStateOf(listOf<SettingsChapter>())
    var settingsLevel by mutableStateOf("main")
    /** (name, words) of the levels, the switch's tooltip, the mark before an advanced
     *  chapter's name among the search results. */
    var settingsLevels by mutableStateOf(listOf<Pair<String, String>>())
    var settingsLevelTip by mutableStateOf("")
    var settingsAdvancedMark by mutableStateOf("")
    /** The chapters the level shown draws now. */
    val settings: List<SettingsChapter>
        get() = if (settingsLevel == "advanced") settingsAdvanced else settingsMain
    // the options a new version brought that config.toml doesn't have yet: the button's
    // words ("Add the new options (N)"), "" when there are none
    var settingsNews by mutableStateOf("")
    /** The looks (core/looks): (name, words) of each, the current one's name ("" — own mix),
     *  the label before them and the tooltip's words. */
    var settingsLooks by mutableStateOf(listOf<Pair<String, String>>())
    var settingsLook by mutableStateOf("")
    var settingsLookLabel by mutableStateOf("")

    var configText by mutableStateOf("")
    var configError by mutableStateOf<String?>(null)
    var saving by mutableStateOf(false)


    var loginServer by mutableStateOf("")
    var loginProxyField by mutableStateOf(false)  // net.proxy_at_login
    var loginProxy by mutableStateOf("")
    var loginWaiting by mutableStateOf(false)
    var loginNeedsCode by mutableStateOf(false)
    var loginBusy by mutableStateOf(false)
    var loginFinishing by mutableStateOf(false)    // the code is in: the token being asked
    var loginError by mutableStateOf<String?>(null)  // under the button, till the next try
    var signup by mutableStateOf<Triple<String, String, String>?>(null)  // url, text, label
    private var loginReady = false    // the core is up: a code coming back can go to it
    private var loginCode: Pair<String, String?>? = null  // a code (and its state) before that
    private val loginNotes = mutableListOf<String>()  // said before the core was up

    /** A step of the login into the session log (a report shows which a phone skips). */
    fun loginNote(text: String) {
        if (!loginReady) { loginNotes += text; return }
        viewModelScope.launch { Core.note(text) }
    }

    private var started = false
    private var version = -1
    private var watcher: Job? = null
    private var threadOnStart: String? = null
    private var laneOnStart: String? = null

    private var settingsOnStart = false
    private var pageOnStart: String? = null    // the screenshots' places (demo only)
    private var profileOnStart: String? = null
    private var composeOnStart = false

    private var startedAt = 0L  // when the core was up (the start's log line)

    fun start(
        demo: Boolean, openThread: String? = null, openLane: String? = null,
        openSettings: Boolean = false, openPage: String? = null, openProfile: String? = null,
        openCompose: Boolean = false,
    ) {
        if (started) return
        started = true
        pageOnStart = openPage
        profileOnStart = openProfile
        composeOnStart = openCompose
        settingsOnStart = openSettings
        this.demo = demo
        threadOnStart = openThread
        laneOnStart = openLane
        viewModelScope.launch {
            val lang = Locale.getDefault().language
            val began = SystemClock.elapsedRealtime()
            val info = Core.start(getApplication(), lang, demo)
            startedAt = SystemClock.elapsedRealtime()
            watchStage()
            // where a slow start goes, in the session's log (and the bug report)
            "start: python ${FedtailApp.pythonMs} ms, core ${startedAt - began} ms".let {
                Log.i("fedtail", it)
                Core.note(it)
            }
            if (info.has("error")) {
                screen = Screen.Failed(info.optString("error") + "\n\n" + info.optString("trace"))
                return@launch
            }
            // the app closed on an exception last time: its trace is in the logs now
            if (info.optBoolean("crashed") && !demo) {
                val app = getApplication<Application>()
                asking = Asking.Confirm(app.getString(R.string.crashed_text), title =
                    app.getString(R.string.crashed_title), yesLabel = app.getString(R.string.report_send),
                    noLabel = app.getString(R.string.not_now),
                    yes = { shareReport(deviceFacts(app)) })
            }
            afterStart()
        }
    }

    private suspend fun afterStart() {
        val st = Core.state()
        val app = getApplication<Application>()
        if (Core.failed(st) == null) language(st.optString("language"))
        // the file had an error: this run goes with the defaults; Config fixes it
        st.optString("config_error").takeIf { it.isNotBlank() }?.let {
            message = app.getString(R.string.config_broken, it)
        }
        when {
            Core.failed(st) != null -> screen = Screen.Failed(Core.failed(st)!!)
            st.optBoolean("logged_in") -> openMain()
            else -> {
                loginProxyField = st.optBoolean("proxy_at_login")
                loginProxy = st.optString("proxy")
                signup = st.optJSONObject("signup")?.let {
                    Triple(it.optString("url"), it.optString("text"), it.optString("label"))
                }
                // a login begun before the app closed (the phone shut it while the browser
                // was out): its server and "waiting" again, not an empty form
                st.optString("login_pending").takeIf { it.isNotBlank() }?.let {
                    if (loginServer.isBlank()) loginServer = it.substringAfter("://")
                    loginWaiting = true
                }
                loginNotes.forEach { Core.note(it) }
                loginNotes.clear()
                Core.note("login screen: begun=${st.optString("login_pending").isNotBlank()} " +
                    "code=${loginCode != null}")
                screen = Screen.Login
                loginReady = true
                // the browser brought the code back to an app started anew (the phone
                // had closed it meanwhile): the core keeps the login begun, it goes on
                loginCode?.let { loginCode = null; loginWaiting = true; finishLogin(it.first, it.second) }
            }
        }
    }

    // ---- logging in --------------------------------------------------------------------
    fun beginLogin(openBrowser: (String) -> Unit) {
        if (loginBusy || loginServer.isBlank()) return
        loginBusy = true
        loginError = null
        viewModelScope.launch {
            val got = Core.loginBegin(loginServer, if (loginProxyField) loginProxy else null)
            loginBusy = false
            Core.failed(got)?.let { loginError = it; return@launch }
            loginNeedsCode = !got.optBoolean("redirect")
            loginWaiting = true
            val url = got.optString("url")
            // nothing to allow in a browser (a Nostr account): the login is done at once
            if (url.isEmpty()) { finishLogin(got.optString("code", "-")); return@launch }
            openBrowser(url)
        }
    }

    /** The code: back from the browser (fedtail://oauth) or pasted. One that comes back
     *  before the core is up (the app started anew by it) waits for it: never lost.
     *  state: what came beside it, for the core to check; null — typed by a person. */
    fun finishLogin(code: String, state: String? = null) {
        if (code.isBlank()) return
        if (!loginReady) { loginCode = code to state; return }
        if (loginBusy) {
            viewModelScope.launch { Core.note("login: a code while busy — dropped") }
            return
        }
        loginBusy = true
        loginFinishing = true
        loginError = null
        viewModelScope.launch {
            val got = Core.loginFinish(code, state)
            Core.failed(got)?.let {
                loginBusy = false
                loginFinishing = false
                Core.note("login: finish failed: $it")
                loginError = it; return@launch
            }
            loginWaiting = false
            // "finishing…" and no button until the lanes are there: the first round takes
            // seconds, and the empty form under it was taken for a failed login — a second
            // one revoked the first's token (02.11)
            openMain()
            loginBusy = false
            loginFinishing = false
        }
    }

    /** The server's page said no ("deny", or its error): said under the button. */
    fun loginRefused(text: String) {
        loginError = text
        viewModelScope.launch { Core.note("login: the server said no: $text") }
    }

    // ---- the overview and the lanes ------------------------------------------------------
    var merged by mutableStateOf(false)      // all accounts in one window
    var mergePinned by mutableStateOf(false) // ui.merge in the config: no switch then
    private var announceMinutes = 30           // poll.announcements_minutes (0: at the start)
    var accountCount by mutableStateOf(1)

    /** ★ / ♻ / ↩ from another account of the window (the card's ⋯ → "As…"). */
    fun actAs(p: PostItem, tag: String, action: String) {
        message = getApplication<Application>().getString(R.string.act_as_wait)
        viewModelScope.launch {
            val got = Core.actAs(p.sid, tag, action)
            Core.failed(got)?.let { message = it; return@launch }
            got.optJSONObject("post")?.let { compose(parsePost(it)) }
            str(got, "message").takeIf { it.isNotBlank() }?.let { message = it }
        }
    }

    /** ≡ → Try a theme: one of the windows' themes for this run; the config keeps its own. */
    fun tryTheme() {
        viewModelScope.launch {
            val got = Core.themes()
            Core.failed(got)?.let { message = it; return@launch }
            val list = got.optJSONArray("themes") ?: JSONArray()
            asking = Asking.Choose(str(got, "title"), str(got, "tip"),
                (0 until list.length()).map { list.getJSONObject(it) }.map { t ->
                    str(t, "name") to ((if (t.optBoolean("on")) "● " else "") + str(t, "label"))
                }, "") { name, _ ->
                viewModelScope.launch {
                    val r = Core.tryTheme(name)
                    Core.failed(r)?.let { message = it; return@launch }
                    loadTheme()
                    str(r, "message").takeIf { it.isNotBlank() }?.let { message = it }
                }
            }
        }
    }

    /** ≡ → Save the theme to a file: the core packs the theme on screen with its manual
     *  (frontends/themepack), written where the reader chose (the system's picker). */
    fun themeSaveTo(uri: Uri) {
        val app = getApplication<Application>()
        viewModelScope.launch {
            val got = Core.themeSave()
            Core.failed(got)?.let { message = it; return@launch }
            try {
                withContext(Dispatchers.IO) {
                    val out = app.contentResolver.openOutputStream(uri, "wt") ?: error("unwritable")
                    out.use { o -> File(got.optString("path")).inputStream().use { it.copyTo(o) } }
                }
                message = str(got, "message")
            } catch (e: Exception) {
                message = e.message ?: e.toString()
            }
        }
    }

    /** ≡ → Add a theme from a file: the zip picked, copied here and taken by the core
     *  into the themes folder; one of the same name — asked first. */
    fun themeAddFrom(uri: Uri) {
        val app = getApplication<Application>()
        viewModelScope.launch {
            val file = File(app.cacheDir, "theme-in-${System.nanoTime()}.zip")
            try {
                withContext(Dispatchers.IO) {
                    val inp = app.contentResolver.openInputStream(uri) ?: error("unreadable")
                    inp.use { i -> file.outputStream().use { i.copyTo(it) } }
                }
            } catch (e: Exception) {
                message = e.message ?: e.toString(); return@launch
            }
            suspend fun take(replace: Boolean) {
                val got = Core.themeAdd(file.absolutePath, replace)
                Core.failed(got)?.let { message = it; file.delete(); return }
                if (got.has("ask")) {
                    asking = Asking.Confirm(str(got, "ask"), {
                        viewModelScope.launch { take(true) }
                    })
                    return
                }
                file.delete()
                message = str(got, "message")
            }
            take(false)
        }
    }

    /** ≡ → All accounts in one window: the core made anew with (or without) the others. */
    fun toggleMerge() {
        viewModelScope.launch {
            val got = Core.merge(!merged)
            Core.failed(got)?.let { message = it; return@launch }
            restartScreens()
        }
    }

    var themeColors by mutableStateOf<Map<String, String>>(emptyMap()) // ui.theme's; {}: system
    var themeLight by mutableStateOf(true)
    var themeName by mutableStateOf("")  // the theme on screen: the saved file's name

    var themeFont by mutableStateOf<androidx.compose.ui.text.font.FontFamily?>(null)
    var themeScale by mutableStateOf(1f)
    var themePictures by mutableStateOf<Map<String, ThemePic>>(emptyMap())
    var themeShape by mutableStateOf(Shape())  // appearance.corners, appearance.relief

    private suspend fun loadTheme() {
        val got = Core.theme()
        if (Core.failed(got) != null) return
        val c = got.optJSONObject("colors") ?: JSONObject()
        themeColors = c.keys().asSequence().associateWith { c.optString(it) }
        themeLight = got.optBoolean("light", true)
        themeName = got.optString("name")
        val font = got.optJSONObject("font") ?: JSONObject()
        val text = font.optJSONObject("text")
        themeFont = fontFamilyOf(text?.let { t -> t.keys().asSequence().associateWith { t.optString(it) } })
        themeScale = font.optDouble("scale", 1.0).toFloat().coerceIn(0.8f, 1.6f)
        val shape = got.optJSONObject("shape") ?: JSONObject()
        themeShape = Shape(shape.optBoolean("square"), shape.optBoolean("relief"))
        val pics = Core.pictures()
        themePictures = if (Core.failed(pics) != null) emptyMap() else
            pics.keys().asSequence().associateWith { k ->
                val o = pics.getJSONObject(k)
                ThemePic(o.optString("svg"), o.optString("png"))
            }
    }

    private suspend fun openMain() {
        loadTheme()
        val began = SystemClock.elapsedRealtime()
        Core.network(onWifi())  // before it opens: phone.stream decides on the live stream
        val got = Core.open()
        ("open: ${SystemClock.elapsedRealtime() - began} ms" + (if (startedAt > 0)
            ", ${SystemClock.elapsedRealtime() - startedAt} ms after the core" else "")).let {
            Log.i("fedtail", it)
            Core.note(it)
        }
        Core.failed(got)?.let {
            val again = got.optInt("again")
            when {
                // the token refused: the core logged out (common/connecting) — the login
                got.optBoolean("relogin") -> { message = it; afterStart() }
                // a server slow to answer is no "the core didn't start" (23.11): said under
                // the opossum, and connected again in a while, as the windows do
                again > 0 -> {
                    startingNote = it
                    delay(again * 1000L)
                    startingNote = ""
                    openMain()
                }
                else -> screen = Screen.Failed(it)
            }
            return
        }
        startingNote = ""
        val me = got.optJSONObject("me") ?: JSONObject()
        handle = me.optString("handle")
        myId = me.optJSONObject("me")?.optString("id").orEmpty()
        myAvatar = me.optJSONObject("me")?.optString("avatar").orEmpty()
        newestFirst = me.optString("order") == "newest_first"
        markOnScroll = me.optString("mark_read", "on_scroll") == "on_scroll"
        dwellMs = me.optLong("dwell_ms", 350L).coerceAtLeast(0L)
        mediaLook = MediaLook(grid = me.optString("media_grid", "natural"),
            alt = me.optString("alt_text", "tooltip"),
            gifvPlay = me.optString("gifv", "play") == "play",
            viewerOutside = me.optString("image_viewer", "internal") == "browser")
        directMark = me.optString("direct_mark", "frame")
        defaultVisibility = me.optString("visibility", "followers")
        hideSensitive = me.optString("sensitive_media", "hide") != "show"
        expandCw = me.optBoolean("expand_cw")
        prefetch = me.optString("prefetch", "previews")
        commandLine = me.optBoolean("command_line")
        postMore = me.optBoolean("post_more", true)
        postCounts = me.optBoolean("post_counts", true)
        me.optJSONArray("post_parts")?.let { a -> postParts = (0 until a.length()).map { a.optString(it) }.toSet() }
        me.optJSONArray("lane_tools")?.let { a -> laneTools = (0 until a.length()).map { a.optString(it) }.toSet() }
        me.optJSONArray("sidebar_parts")?.let { a -> sidebarParts = (0 until a.length()).map { a.optString(it) }.toSet() }
        overview = me.optString("overview", "lanes")
        layoutPref = me.optString("layout", "auto")
        toNewBottom = me.optString("to_new", "bottom") != "top"
        threadReplyBar = me.optBoolean("thread_reply_bar", true)
        holdSelects = me.optString("hold_text", "select") != "menu"
        merged = me.optBoolean("merged")
        mergePinned = me.optBoolean("merge_pinned")
        announceMinutes = me.optInt("announcements_minutes", 30)
        accountCount = me.optInt("accounts", 1)
        // phone.push: UnifiedPush when a distributor is there (not in the demo: no server)
        if (!demo) Push.setUp(getApplication(), me.optString("push", "auto"))
        val arr = got.optJSONArray("lanes") ?: JSONArray()
        lanes = parseLanes(arr)
        // the core says which (ui.start_lane); none marked — "none": the overview first
        val marked = (0 until arr.length()).map { arr.getJSONObject(it) }
            .firstOrNull { it.optBoolean("start") }?.optString("name")
        startLane = marked ?: lanes.firstOrNull()?.name
        loadHub()
        current = null
        screen = Screen.Main
        watchNetwork()
        // a notification's lane first; else ui.start_lane ("last", a lane) in one column
        // too — the phone opened on the overview whatever it said (a report, 09.11)
        (laneOnStart ?: marked)?.let { showLane(it) }
        laneOnStart = null
        watch()
        threadOnStart?.let { openThread(it) }
        threadOnStart = null
        if (settingsOnStart) openSettings()
        settingsOnStart = false
        pageOnStart?.let { openPage(it) }
        sharedOnStart?.let { openShared(it, sharedBrowser) }
        sharedOnStart = null
        profileOnStart?.let { openProfile(it) }
        if (composeOnStart) compose(null)
        pageOnStart = null
        profileOnStart = null
        composeOnStart = false
    }

    private suspend fun loadHub() {
        val got = Core.hub()
        if (Core.failed(got) != null) return
        val secs = got.optJSONArray("sections") ?: JSONArray()
        hub = (0 until secs.length()).map { i ->
            val s = secs.getJSONObject(i)
            val arr = s.optJSONArray("lanes") ?: JSONArray()
            HubSection(s.optString("key"), (0 until arr.length()).map { j ->
                val l = arr.getJSONObject(j)
                HubLane(l.optString("name"), l.optString("title"), l.optInt("unread"),
                    l.optString("peek"), l.optBoolean("capped"),
                    if (sidebarParts.contains("counts")) l.optInt("fresh") else 0,
                    l.optInt("pos"), l.optString("group"), sidebarParts.contains("counts"))
            })
        }
        val order = got.optJSONArray("order") ?: JSONArray()
        hubOrder = (0 until order.length()).map { order.getString(it) }
        val pin = got.optJSONArray("pinned") ?: JSONArray()
        hubPinned = (0 until pin.length()).map { pin.getString(it) }
        val st = got.optJSONArray("strip") ?: JSONArray()
        strip = (0 until st.length()).map { st.getJSONObject(it) }
            .map { StripLane(it.optString("name"), it.optString("icon"), it.optBoolean("main")) }
        stripIcons = got.optString("lane_strip", "icons") == "icons"
        stripOff = got.optString("lane_strip", "icons") == "off"
        val ov = got.optJSONArray("overview") ?: JSONArray()
        hubOverview = (0 until ov.length()).map { i ->
            val o = ov.getJSONObject(i)
            val n = o.optJSONArray("names") ?: JSONArray()
            OverviewSection(o.optString("key"), o.optString("title"),
                (0 until n.length()).map { n.getString(it) }, o.optBoolean("tiles"))
        }
        hubUnread = got.optInt("unread")
        hubWithNews = got.optInt("with_news")
        hubSlow = got.optString("slow")
    }

    /** The tiles: phone.pinned in its order, or (none pinned) every lane with a count;
     *  each with "is it yours" (tinted when there's news). */
    fun tileLanes(): List<Pair<HubLane, Boolean>> {
        val all = hub.flatMap { s -> s.lanes.map { it to (s.kind == "you") } }
        if (hubPinned.isEmpty()) return all.filter { (l, _) -> hub.any { s -> s.kind != "browse" && l in s.lanes } }
            .sortedBy { it.first.pos }
        return hubPinned.mapNotNull { name -> all.firstOrNull { it.first.name == name } }
    }

    /** Under the tiles, as rows: (lane, only browsed — no count). */
    fun restLanes(): List<Pair<HubLane, Boolean>> {
        val tiles = tileLanes().map { it.first.name }.toSet()
        return hub.flatMap { s -> s.lanes.map { it to (s.kind == "browse") } }
            .filter { it.first.name !in tiles }
            .sortedBy { it.first.pos } // as the set has them, its sections in their order
    }

    var editTiles by mutableStateOf(false) // "change" over the tiles: rows to move / remove
    var hubOverview by mutableStateOf(listOf<OverviewSection>())

    /** A lane of the overview by name, and whether it is addressed to me (tinted). */
    fun hubLane(name: String): Pair<HubLane, Boolean>? =
        hub.firstNotNullOfOrNull { s -> s.lanes.firstOrNull { it.name == name }?.let { it to (s.kind == "you") } }

    /** Only browsed (no count): a row says "browsed" for it. */
    fun hubBrowsed(name: String) = hub.any { s -> s.kind == "browse" && s.lanes.any { it.name == name } }

    fun editPins() {
        editTiles = true
        if (columns == 1) toOverview()
    }

    /** Pin or unpin a lane as a tile, or move it (by -1 / +1); [] back means "every lane". */
    fun pinTile(name: String, on: Boolean) {
        val now = tileLanes().map { it.first.name }
        val next = if (on) (if (name in now) now else now + name) else now - name
        savePins(next)
    }

    fun moveTile(name: String, by: Int) {
        val now = tileLanes().map { it.first.name }.toMutableList()
        val i = now.indexOf(name)
        val j = i + by
        if (i < 0 || j < 0 || j >= now.size) return
        now[i] = now[j].also { now[j] = now[i] }
        savePins(now)
    }

    private fun savePins(names: List<String>) {
        hubPinned = names
        viewModelScope.launch {
            Core.failed(Core.pin(names))?.let { message = it }
            loadHub()
        }
    }

    fun laneTitle(name: String): String =
        hub.flatMap { it.lanes }.firstOrNull { it.name == name }?.title
            ?: lanes.firstOrNull { it.name == name }?.title ?: name

    fun unreadOf(name: String): Int = hub.flatMap { it.lanes }.firstOrNull { it.name == name }?.unread ?: 0

    /** The next lane with news after this one, in reading order (yours first): or null. */
    fun nextLane(after: String? = current): HubLane? {
        val all = hub.filter { it.kind != "browse" }.flatMap { it.lanes }
        val names = all.map { it.name }
        val from = after?.let { names.indexOf(it) } ?: -1
        val rest = all.drop(from + 1) + all.take(maxOf(from, 0))
        return rest.firstOrNull { it.unread > 0 && it.name != after }
    }

    /** Columns side by side: the lane pane never stands empty — the lane of last time. */
    /** A wide screen shows a lane beside the overview: the start lane, if none is open.
     *  What is open over it stays: the phone turned on its side with the editor (or a
     *  thread, a profile, the settings) opened from the overview closed it and its words
     *  went out of sight (24.11). */
    fun openStartLane() {
        if (current == null) (startLane ?: lanes.firstOrNull()?.name)?.let {
            showLane(it, keepPlaces = true)
            byWidth = it
        }
    }

    /** One column again: the lane the wide screen brought in (nobody opened it) goes —
     *  the reader was on the overview, and is again. One they opened themselves stays. */
    fun closeStartLane() {
        if (byWidth != null && byWidth == current) current = null
        byWidth = null
    }
    private var byWidth: String? = null

    fun showLane(name: String, keepPlaces: Boolean = false) {
        current = name
        title = laneTitle(name)
        posts = emptyList()
        divider = null
        if (!keepPlaces) places = emptyList()
        byWidth = null
        // the lane before's search isn't this one's
        findIds = emptyList(); findAt = 0; findWords = ""
        viewModelScope.launch { loadLane(name, keep = false) }
    }

    fun toOverview() {
        current = null
        places = emptyList()
        viewModelScope.launch { loadHub() }
    }

    private val laneLoads = LaneLoads()

    private suspend fun loadLane(name: String, keep: Boolean) {
        val turn = laneLoads.begin(posts)
        try { takeLane(name, keep, turn) } finally { laneLoads.end() }
    }

    private suspend fun takeLane(name: String, keep: Boolean, turn: Int) {
        val got = Core.lane(name, keep)
        Core.failed(got)?.let { message = it; return }
        if (name != current) return // the reader moved on meanwhile
        title = got.optString("title").ifBlank { laneTitle(name) }
        laneSwitches = parseSwitches(got)
        val had = if (keep) posts else emptyList()
        val fresh = withContext(Dispatchers.Default) {  // hundreds of posts: not between two frames
            val now = withEvents(parsePosts(got.optJSONArray("posts")), got.optJSONArray("events"))
            sameAsBefore(had, if (newestFirst) now.reversed() else now)
        }
        if (name != current) return
        val list = laneLoads.take(turn, keep, posts, fresh) ?: return
        posts = list
        laneOlder = got.optBoolean("older")
        val div = got.optJSONObject("divider")
        divider = div?.let { d ->
            list.firstOrNull { it.id == d.optString("before") }?.key?.let { it to d.optString("text") }
        }
        // where reading starts, the core's (feed.start_at, "new below"): none — the newest end
        startKey = got.optString("start").takeIf { it.isNotBlank() }
            ?.let { s -> list.firstOrNull { it.id == s }?.key }
        startBottom = got.optString("start_where") == "bottom"
        if (!keep) {
            opening += 1
            // read.mark_read = "on_open": read as it opens — the core's decision, as the
            // windows' (the phone marked only while scrolling: 21.11)
            got.optJSONArray("read_on_open")?.let { arr ->
                val now = (0 until arr.length()).map { arr.getString(it) }.toSet()
                val ids = list.filter { it.unread && (it.id in now || it.key in now) }.map { it.id }
                if (ids.isNotEmpty()) viewModelScope.launch { Core.read(ids) }
            }
        }
        pendingAim?.let { key -> if (list.any { it.key == key }) { aimKey = key; pendingAim = null } }
        // feed.on_new = "jump_to_newest": new cards came — to the newest end, the core's
        // word (common/lane.jumps_to_new; the phone stood where it was, 21.11)
        if (keep && got.optBoolean("jump") && list.isNotEmpty())
            aimKey = (if (newestFirst) list.first() else list.last()).key
    }

    var laneSwitches by mutableStateOf<LaneSwitches?>(null)

    private fun parseSwitches(o: JSONObject): LaneSwitches {
        val fs = o.optJSONArray("filters") ?: JSONArray()
        val conv = o.optJSONObject("conversations") ?: JSONObject()
        val cw = conv.optJSONArray("words") ?: JSONArray()
        val media = o.optJSONObject("media") ?: JSONObject()
        val kinds = media.optJSONArray("kinds") ?: JSONArray()
        return LaneSwitches(str(o, "info"),
            (0 until fs.length()).map { fs.getJSONArray(it) }
                .map { Triple(it.optString(0), it.optString(1), it.optString(2)) },
            str(o, "filter"), conv.optBoolean("offered"), conv.optBoolean("on"),
            (0 until cw.length()).map { cw.optString(it) },
            media.optBoolean("active"), str(media, "label"), str(media, "all"),
            (0 until kinds.length()).map { kinds.getJSONArray(it) }
                .map { Triple(it.optString(0), it.optString(1), it.optBoolean(2)) },
            o.optJSONObject("clear")?.let { str(it, "label") to str(it, "tip") },
            o.optBoolean("write", true))
    }

    /** "Clear" over a lane of events only: every notification, on the server too (asked first). */
    fun laneClear(confirmed: Boolean = false) {
        val name = current ?: return
        viewModelScope.launch {
            val got = Core.laneClear(name, confirmed)
            Core.failed(got)?.let { message = it; return@launch }
            str(got, "confirm").takeIf { it.isNotBlank() }?.let {
                asking = Asking.Confirm(it, { laneClear(confirmed = true) })
                return@launch
            }
            loadLane(name, keep = true)
            loadHub()
        }
    }

    /** A switch of the lane's header: {filter} | {conversations} | {media, on}. */
    fun laneSet(body: JSONObject) {
        val name = current ?: return
        viewModelScope.launch {
            Core.failed(Core.laneSet(body.put("name", name)))?.let { message = it; return@launch }
            loadLane(name, keep = true)
        }
    }

    // ---- finding: in the lane, deeper, in every lane (common/find.py) -------------------
    var findOpen by mutableStateOf(false)
    var findText by mutableStateOf("")
    var findIds by mutableStateOf(listOf<String>())
    var findAt by mutableStateOf(0)
    var findWords by mutableStateOf("")       // "2 of 5", "nothing"
    var aimKey by mutableStateOf<String?>(null) // the list stands on this post (a match)
    private var pendingAim: String? = null       // …once the lane opened has it

    fun find(step: Int = 0) {
        val name = current ?: return
        val q = findText.trim()
        if (q.isBlank()) return
        viewModelScope.launch {
            if (step == 0) {
                val got = Core.find(name, q)
                Core.failed(got)?.let { message = it; return@launch }
                if (name != current) return@launch
                val ids = got.optJSONArray("ids") ?: JSONArray()
                findIds = (0 until ids.length()).map { ids.optString(it) }
                findAt = 0
                findWords = str(got, "text")
            } else if (findIds.isNotEmpty()) {
                findAt = Math.floorMod(findAt + step, findIds.size)
                findWords = "${findAt + 1} / ${findIds.size}"
            }
            findIds.getOrNull(findAt)?.let { id ->
                posts.firstOrNull { it.id == id || it.sid == id }?.let { aimKey = it.key }
            }
        }
    }

    /** "Deeper": the lane grows down to an older match. */
    fun findDeeper() {
        val name = current ?: return
        viewModelScope.launch {
            val got = Core.findDeeper(name, findText.trim())
            Core.failed(got)?.let { message = it; return@launch }
            str(got, "text").takeIf { it.isNotBlank() }?.let { findWords = it }
            loadLane(name, keep = true)
            find()
        }
    }

    /** "In every lane": the matches, lane by lane; one picked — its lane, standing on it. */
    fun findEverywhere() {
        val q = findText.trim()
        if (q.isBlank()) return
        viewModelScope.launch {
            val got = Core.findEverywhere(q)
            Core.failed(got)?.let { message = it; return@launch }
            val hits = got.optJSONArray("hits") ?: JSONArray()
            if (hits.length() == 0) { message = str(got, "text"); return@launch }
            asking = Asking.Choose(str(got, "text"), "", (0 until hits.length()).map { i ->
                val h = hits.getJSONObject(i)
                i.toString() to str(h, "title")
            }.distinctBy { it.second }.let { firsts ->
                // one row a lane: its first match (the list says how many all in all)
                firsts
            }, "") { pick, _ ->
                val h = hits.getJSONObject(pick.toInt())
                pendingAim = str(h, "item").ifBlank { str(h, "id") }
                viewModelScope.launch {
                    // further back than the lane shows: it grows down to the match first
                    Core.reveal(str(h, "lane"), h.optInt("index"))
                    showLane(str(h, "lane"))
                }
            }
        }
    }

    fun pollRefresh(p: PostItem) {
        viewModelScope.launch {
            val got = Core.pollRefresh(p.sid)
            Core.failed(got)?.let { message = it; return@launch }
            val now = parsePost(got)
            val swap = { x: PostItem ->
                if (x.sid == p.sid) x.withPollOf(now) else x
            }
            swapEverywhere(swap)
        }
    }

    var threadCwOpen by mutableStateOf(false) // ⚠ over a thread: every warning open
    /** The top comments whose branch is folded away (the windows' "-"), and the thread as
     *  it is shown then: what the core named as each one's branch is left out. */
    var threadFolded by mutableStateOf(setOf<String>())
    val threadShown: List<PostItem>
        get() {
            if (threadFolded.isEmpty()) return threadPosts
            val away = threadPosts.filter { it.id in threadFolded }.flatMap { it.branch }.toSet()
            return threadPosts.filter { it.id !in away }
        }
    /** The folded branch that hides this comment opens (a reply just sent into it, the
     *  next new comment): what is aimed at must be there to stand on. */
    fun unfoldFor(id: String?) {
        if (id == null || threadFolded.isEmpty()) return
        val over = threadPosts.filter { it.id in threadFolded &&
            it.branch.any { b -> b == id || threadPosts.any { p -> p.id == b && p.sid == id } } }
        if (over.isNotEmpty()) {
            threadFolded = threadFolded - over.map { it.id }.toSet()
            keepFolds()
        }
    }
    fun toggleFold(id: String) {
        threadFolded = if (id in threadFolded) threadFolded - id else threadFolded + id
        keepFolds()
    }
    /** threads.remember_folded: what is folded now, kept by the core for the next time
     *  this thread is opened — here or in a window (the core says whether it keeps). */
    private var threadRemember = false
    // the comments new as the thread opened (threads.highlight_new): lit while it is open,
    // whatever was read since — kept for the visit, as every interface does
    private var threadFresh = emptySet<String>()

    private fun lit(posts: List<PostItem>, on: Boolean): List<PostItem> {
        if (!on) return posts
        threadFresh = threadFresh + posts.drop(1).filter { it.unread || it.fresh }.map { it.sid }
        return posts.map { if (it.sid in threadFresh) it.copy(fresh = true) else it }
    }
    private fun keepFolds() {
        if (!threadRemember) return
        val root = threadPosts.firstOrNull()?.id ?: return
        val ids = JSONArray(threadFolded.toList()).toString()
        viewModelScope.launch { Core.threadFold(root, ids) }
    }

    var laneOlder by mutableStateOf(false)   // "earlier" can bring older posts
    var loadingOlder by mutableStateOf(false)

    /** "Earlier" at the lane's top: older posts from the server (history counts as read). */
    /** "Earlier": older posts from the server. ahead: the button came in sight
     *  (reading.older_ahead) — the core decides whether to ask (core.older_ahead). */
    fun loadOlder(ahead: Boolean = false) {
        val name = current ?: return
        if (loadingOlder) return
        loadingOlder = true
        viewModelScope.launch {
            val got = Core.older(name, ahead)
            if (ahead && !got.optBoolean("asked", true)) { loadingOlder = false; return@launch }
            Core.failed(got)?.let { message = it }
            if (name == current && got.optInt("n") == 0 && !got.has("error")) laneOlder = false
            loadLane(name, keep = true)
            loadingOlder = false
        }
    }

    fun refresh(pulled: Boolean = false) {
        if (pulled) pulling = true else refreshing = true
        viewModelScope.launch {
            // answered when the round is over (a minute at most): the bar goes then, and
            // how it went is said — "Updated: 3 new", "nothing new", "Not updated: …"
            // (the windows' words); the news themselves come through watch()
            val got = Core.refresh()
            (Core.failed(got) ?: got.optString("message").ifBlank { null })?.let { message = it }
            pulling = false
            refreshing = false
        }
    }

    /** "Mark all read", as the windows' button: the whole lane in the core, not only
     *  the posts loaded here; the overview's counts follow. */
    /** "Mark all read": the posts read at once here, and to the core in 5 s — "Undo"
     *  meanwhile takes it all back (read marks are never taken back once they go: sync
     *  only adds them up). */
    private var readLater: kotlinx.coroutines.Job? = null
    var readUndo by mutableStateOf<String?>(null)  // the lane whose "all read" may be undone
    private var readBefore: List<PostItem> = emptyList()

    fun markLaneRead() {
        val name = current ?: return
        // another lane's "all read" still waiting for its Undo: it goes to the core now —
        // cancelled with the timer, that lane came back unread after a refresh (24.11)
        val waiting = readUndo
        readLater?.cancel()
        if (waiting != null && waiting != name) viewModelScope.launch {
            Core.laneRead(waiting)
            loadHub()
        }
        readBefore = posts
        posts = posts.map { if (it.unread) it.copy(unread = false) else it }
        readUndo = name
        readLater = viewModelScope.launch {
            delay(5000)
            readUndo = null
            Core.laneRead(name)
            loadHub()
        }
    }

    fun undoLaneRead() {
        readLater?.cancel()
        readLater = null
        if (readUndo == current) posts = readBefore
        readUndo = null
    }

    private var stoodKey: String? = null

    /** The card on top of the screen, the scroll standing: where the lane opens next
     *  time, on the phone or anywhere else (LaneModel.stood). */
    private var shownKeys: List<String> = emptyList()

    /** The posts on screen: their numbers asked again in a while (core/counts.py). */
    fun onScreen(keys: List<String>) {
        if (keys == shownKeys) return
        shownKeys = keys
        val ids = posts.filter { it.key in keys }.map { it.id }
        if (ids.isNotEmpty()) viewModelScope.launch { Core.onScreen(ids) }
    }

    fun stood(key: String, end: Boolean) {
        val lane = current ?: return
        val k = if (end) "" else key // at the lane's end: no place kept, it opens as ever
        // (per lane: the end of one lane and then of another are two places to keep —
        // the second went unsaved while the key alone was remembered, 24.11)
        val mark = lane + "\u0000" + k
        if (mark == stoodKey || (!end && posts.none { it.key == key })) return
        stoodKey = mark
        viewModelScope.launch { Core.stood(lane, k, end) }
    }

    fun markRead(keys: Collection<String>, inThread: Boolean = false) {
        val list = if (inThread) threadPosts else posts
        val ids = list.filter { it.key in keys && it.unread }.map { it.id }
        if (ids.isEmpty()) return
        val seen = { p: PostItem -> if (p.id in ids) p.copy(unread = false) else p }
        posts = posts.map(seen)
        threadPosts = threadPosts.map(seen)
        viewModelScope.launch { Core.read(ids) }
    }

    private var threadSeq = 0 // the core's "a thread grew" count, as last seen

    // ---- the server's announcements (ui.announcements = "banner"): the windows' strip --------
    var announces by mutableStateOf(listOf<Announce>())
    var announceOk by mutableStateOf("")
    private var announcedAt = 0L

    /** Asked at the start and every poll.announcements_minutes (0: at the start only),
     *  as the windows' core asks — the phone kept half an hour whatever it said. */
    private suspend fun checkAnnouncements(force: Boolean = false) {
        val now = System.currentTimeMillis()
        if (!force && announcedAt > 0 &&
            (announceMinutes <= 0 || now - announcedAt < announceMinutes * 60 * 1000L)) return
        announcedAt = now
        val got = Core.announcements()
        if (Core.failed(got) != null) return
        announceOk = got.optString("ok")
        val arr = got.optJSONArray("items") ?: JSONArray()
        announces = (0 until arr.length()).map { i ->
            val a = arr.getJSONObject(i)
            val rs = a.optJSONArray("reactions") ?: JSONArray()
            Announce(a.optString("id"), a.optString("head"), a.optString("text"),
                (0 until rs.length()).map { j ->
                    val r = rs.getJSONObject(j)
                    Triple(r.optString("name"), r.optInt("count"), r.optBoolean("me"))
                })
        }
    }

    /** "Got it": the server remembers it, the next one shows. */
    fun dismissAnnouncement() {
        val a = announces.firstOrNull() ?: return
        announces = announces.drop(1)
        viewModelScope.launch {
            Core.failed(Core.announcementDismiss(a.id))?.let { message = it }
        }
    }

    /** A reaction on or off — counted at once, as the server will count it. */
    fun reactAnnouncement(a: Announce, name: String) {
        val mine = a.reactions.firstOrNull { it.first == name }?.third ?: false
        val on = !mine
        val rs = a.reactions.map {
            if (it.first == name) Triple(name, maxOf(0, it.second + if (on) 1 else -1), on) else it
        }
        announces = announces.map { if (it.id == a.id) it.copy(reactions = rs) else it }
        viewModelScope.launch {
            Core.failed(Core.announcementReact(a.id, name, on))?.let { message = it }
        }
    }

    /** While on screen: whatever the core learns (a poll, sync) reloads what is shown. */
    private fun watch() {
        if (background || watcher?.isActive == true) return
        watcher = viewModelScope.launch {
            while (isActive) {
                checkAnnouncements()
                val v = Core.waitChange(version, 25)
                // a poll round began or ended: "updating…" / "updated at" on the overview,
                // so a lane with nothing new doesn't look like a dead network
                val st = Core.status()
                if (Core.failed(st) == null) {
                    hubSlow = st.optString("text")
                    busy = st.optBoolean("busy")
                }
                // the server refused the token: said once, then Accounts ("Log in again"),
                // as the web page and the terminal do
                st.optJSONObject("auth_failed")?.takeIf { !authSaid }?.let { a ->
                    authSaid = true
                    asking = Asking.Confirm(a.optString("text"), { openPage("accounts") },
                        a.optString("title"), a.optString("button"))
                }
                // the core's own question (a Nostr account with no follow list): once each
                st.optJSONObject("ask")?.takeIf { it.optInt("n") != askSaid }?.let { a ->
                    askSaid = a.optInt("n")
                    val n = askSaid
                    asking = Asking.Confirm(a.optString("text"), { askAnswer(n, true) },
                        a.optString("title"), a.optString("yes"), no = { askAnswer(n, false) })
                }
                val grew = st.optInt("threads")
                if (v != version) {
                    version = v
                    // the windows' notes into the shade, but the open lane's (unless
                    // notify.when_focused); the core's errors said here, as the windows do
                    val notes = Core.notes(Notifier.lastSeq, if (Notifier.visible) current ?: "" else "")
                    notes.optJSONArray("errors")?.let { e ->
                        if (e.length() > 0) message = e.optString(e.length() - 1)
                    }
                    Notifier.take(getApplication(), notes)
                    Core.lanes()?.let { lanes = parseLanes(it) }
                    loadHub()
                    current?.let { loadLane(it, keep = true) }
                    // an open thread grows by itself: replies from other servers, edits
                    if (grew != threadSeq) {
                        threadSeq = grew
                        (place as? Place.Thread)?.let { reloadThread(it.focus) }
                    }
                    refreshing = false
                    pulling = false
                }
            }
        }
    }

    private var authSaid = false
    private var askSaid = 0

    private fun askAnswer(n: Int, yes: Boolean) {
        viewModelScope.launch {
            val got = Core.askAnswer(n, yes)
            message = Core.failed(got) ?: got.optString("said").ifBlank { null }
        }
    }

    private var sharedOnStart: String? = null

    /** A link or words from another app: a post or profile my server finds opens here,
     *  another link goes to the browser, words are searched (the windows' search place). */
    fun openShared(text: String, browser: (String) -> Unit) {
        val words = text.trim().take(500)
        if (words.isBlank()) return
        if (screen != Screen.Main) {
            sharedOnStart = words
            sharedBrowser = browser
            return
        }
        val url = Regex("""https?://\S+""").find(words)?.value?.trimEnd('.', ',', ')', '»', '"')
        if (url == null) {
            openPage("search", words)
            return
        }
        viewModelScope.launch {
            val got = Core.resolve(url)
            when (got.optString("found")) {
                "thread" -> openThread(got.optString("id"))
                "account" -> openProfile(got.optString("id"))
                else -> browser(url)
            }
        }
    }

    private var sharedBrowser: (String) -> Unit = {}

    /** A tap on a note in the shade: its thread, or its lane. */
    fun openFromNote(lane: String?, thread: String?) {
        if (screen != Screen.Main) {
            threadOnStart = thread?.takeIf { it.isNotBlank() } ?: threadOnStart
            laneOnStart = lane?.takeIf { it.isNotBlank() } ?: laneOnStart
            return
        }
        when {
            !thread.isNullOrBlank() -> openThread(thread)
            !lane.isNullOrBlank() -> showLane(lane)
        }
    }

    fun onForeground() {
        background = false
        if (screen != Screen.Main) return
        viewModelScope.launch { Core.pause(false); Core.network(onWifi()) }
        watchNetwork()
        watch()
    }

    // phone.stream = "wifi": the live stream only on Wi-Fi — told at every change
    private var networkWatch: ConnectivityManager.NetworkCallback? = null

    private fun connectivity() =
        getApplication<Application>().getSystemService(ConnectivityManager::class.java)

    private fun onWifi(): Boolean {
        val cm = connectivity() ?: return false
        val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return false
        return caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ||
            caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
    }

    private fun watchNetwork() {
        if (networkWatch != null) return
        val cm = connectivity() ?: return
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                val wifi = caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ||
                    caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
                offline = false
                viewModelScope.launch { Core.network(wifi) }
            }
            override fun onLost(network: Network) {
                offline = connectivity()?.activeNetwork == null  // said over the lane
                viewModelScope.launch { Core.network(onWifi()) }
            }
        }
        try {
            cm.registerDefaultNetworkCallback(cb)
            networkWatch = cb
        } catch (e: RuntimeException) {  // no permission, too many callbacks: as it was
            networkWatch = null
        }
    }

    override fun onCleared() {
        networkWatch?.let { cb -> try { connectivity()?.unregisterNetworkCallback(cb) }
                                 catch (e: RuntimeException) { } }
        networkWatch = null
        super.onCleared()
    }

    fun trimMemory(level: Int) {
        if (screen != Screen.Main) return
        viewModelScope.launch { Core.trimMemory(level) }
    }

    private var background = false
    fun onBackground() {
        background = true  // (even while it logs in: the watcher started then went on behind)
        if (screen != Screen.Main) return
        watcher?.cancel()
        viewModelScope.launch { Core.pause(true) }
    }

    // ---- places over the lane ----------------------------------------------------------
    /** Back: the place on top closes; with none, a lane goes back to the overview. */
    // the help's pages gone back from: "forward" brings them again (the windows' →)
    var helpAhead by mutableStateOf(listOf<Place.Page>())

    /** Help: the page gone back from, again. */
    fun helpForward() {
        val next = helpAhead.lastOrNull() ?: return
        helpAhead = helpAhead.dropLast(1)
        places = places + next
        viewModelScope.launch { loadPage(next) }
    }

    fun back(): Boolean {
        if (places.isNotEmpty()) {
            val left = places.last()
            if (left is Place.Page && left.name == "help" && places.dropLast(1).lastOrNull()
                    .let { it is Place.Page && it.name == "help" }) {
                helpAhead = helpAhead + left  // a help page left for the one before it
            }
            // nothing is kept (post.drafts_autosave off): words typed are asked about first
            if (left is Place.Compose && asksToLeave()) {
                discard()
                return true
            }
            if (left is Place.Compose) saveDraft()  // whatever happens next, the text is safe
            places = places.dropLast(1)
            if (left is Place.Page && left !in places) pages.remove(left)
            if (left is Place.Profile && left !in places) profiles.remove(left)
            if (left == Place.Settings) applySettings()
            if (left == Place.Config && place == Place.Settings) {
                viewModelScope.launch { loadSettings() } // the file was edited by hand
            }
            return true
        }
        if (current != null && columns == 1) {
            toOverview()
            return true
        }
        return false
    }

    /** The thread of a post; at: where it stands once loaded — "post", or "first_unread"
     *  (common/links.py THREAD_AT: a card's open_at, a fedtail:threadnew/ link). */
    fun openThread(postId: String, at: String = "post") {
        // a post of the thread open now, tapped: that thread already — not another copy
        // of it on top (a flicker, and Back pressed twice to get out, 31.10)
        if (place is Place.Thread && threadPosts.any { it.sid == postId || it.id == postId }) return
        threadCwOpen = false
        // three columns: the thread pane shows one thread — a new one takes its place
        val keep = if (columns >= 3 && place is Place.Thread) places.dropLast(1) else places
        places = keep + Place.Thread(postId)
        threadPosts = emptyList()
        threadFolded = emptySet()
        threadFresh = emptySet()
        threadHead = null
        watchThreadProgress(postId)
        viewModelScope.launch {
            val got = Core.thread(postId, at)
            // left meanwhile (Back, another thread): its answer isn't this screen's — it
            // filled the next thread with this one's posts and marked them read (24.11)
            val mine = Place.Thread(postId)
            Core.failed(got)?.let {
                message = it
                if (place == mine) back() else places = places.filterNot { p -> p == mine }
                return@launch
            }
            if (threadOnTop() != postId) return@launch
            threadPosts = lit(parsePosts(got.optJSONArray("posts")),
                              got.optBoolean("highlight_new"))
            threadHead = got.optJSONObject("head")
            // folded as it was left (threads.remember_folded), but not over the post it
            // opens at
            threadRemember = got.optBoolean("remember_folded")
            threadFolded = got.optJSONArray("folded")?.let { arr ->
                (0 until arr.length()).map { arr.getString(it) }.toSet() } ?: emptySet()
            unfoldFor(got.optString("focus").ifBlank { postId })
            // read as it opens, unless by hand — the core's decision (common/lane.py)
            got.optJSONArray("read_on_open")?.let { arr ->
                val now = (0 until arr.length()).map { arr.getString(it) }.toSet()
                markRead(threadPosts.filter { it.id in now || it.sid in now }.map { it.key },
                         inThread = true)
            }
            threadAimAt = got.optString("focus").takeIf { it.isNotBlank() && it != postId }
            threadOpening += 1
        }
    }

    private fun watchThreadProgress(postId: String) {
        progressWatch?.cancel()
        threadProgress = ""
        progressWatch = viewModelScope.launch {
            var rounds = 0
            var saidDone = 0
            while (isActive && rounds++ < 120 && (place as? Place.Thread)?.focus == postId) {
                val got = Core.threadProgress(postId)
                if (Core.failed(got) != null) break
                val stage = got.optString("stage")
                val text = got.optString("text")
                val bar = got.optString("bar")
                threadProgress = if (text.isBlank()) "" else listOf(bar, text)
                    .filter { it.isNotBlank() }.joinToString(" ")
                if (stage == "done" || stage == "failed") { if (++saidDone > 8) break }
                else if (stage.isBlank() && rounds > 5) break  // nothing going on
                delay(1000)
            }
            threadProgress = ""
        }
    }

    fun openMedia(items: List<MediaItem>, index: Int) {
        places = places + Place.Media(items, index)
    }

    var textFileBody by mutableStateOf<String?>(null)  // the open text file's words; null — coming

    /** A text file attached to a post (the core reads it: Web.text_file), over the screen. */
    fun openTextFile(p: PostItem, m: MediaItem) {
        textFileBody = null
        val mine = Place.TextFile(m.file.removePrefix("📄 "), m.url)
        places = places + mine
        viewModelScope.launch {
            val r = Core.textFile(p.sid, m.index)
            if (place != mine) return@launch  // closed, another opened: not that one's text
            textFileBody = Core.failed(r) ?: r.optString("text")
        }
    }

    /** Which editor this is: another number once it is cleared (opened, closed, sent). What
     *  comes late — a file copied, a quote — goes to its own editor or nowhere. */
    private var composeTurn = 0
    private var sendingTurn = -1
    /** What is known of one editor's draft; another editor — another one of these. */
    private class Drafting {
        var kept = ""       // what was given to be kept (draftMark): nothing more to write
        var opened = ""     // the editor as it was opened (typedMark): nothing to ask about
        var heard = false   // the draft that was there is shown, or set aside: ours to write
        var dropped = false // thrown away: nothing late brings it back
        var sent = false    // on its way: send() keeps the words if it fails
    }
    private var drafting = Drafting()
    // what could not be kept (snap null: dropped), its editor closed already: tried again
    // (keepUnsaved)
    private class Unsaved(val ed: Drafting?, val key: String, val snap: JSONObject?)
    private val unsaved = mutableListOf<Unsaved>()

    /** The last words of an editor stand for those before them. */
    private fun tryLater(ed: Drafting?, key: String, snap: JSONObject?) {
        if (ed != null) unsaved.removeAll { it.ed === ed }
        unsaved.add(Unsaved(ed, key, snap))
    }
    // the editor's calls about drafts, one after another in the order they were made: each
    // runs in a thread of its own, and an older save came over a newer one
    private val draftTurn = Mutex()
    private var composeInvite = false  // "Call into the thread…": a draft of its own

    /** Is the editor on screen the one being sent (another may be open meanwhile)? The core
     *  has its words then: nothing is kept over them, nothing typed. */
    fun sendingThis() = sending && sendingTurn == composeTurn


    /** parentId: the post answered, when it is on no screen (a redraft of an answer). */
    fun compose(replyTo: PostItem?, parentId: String = "", quote: String = "",
                edit: String = "", invite: Boolean = false, start: String? = null) {
        leaveEditor { openEditor(replyTo, parentId, quote, edit, invite, start) }
    }

    /** The editor on screen or under a place over it (Drafts). */
    private fun composing() = places.lastOrNull { it is Place.Compose } as? Place.Compose

    /** Another editor is asked for while one is open (a card beside it on a tablet, Drafts
     *  over it): its words are kept first, or — nothing is kept (post.drafts_autosave off) —
     *  asked about. taken: the key the core has put another draft under already; words of
     *  this very key go to Drafts, under a name of their own. */
    private fun leaveEditor(taken: String? = null, go: () -> Unit) {
        if (composing() == null) { go(); return }
        if (sendingThis() || discarded) {  // (the core has its words)
            closeEditor()
            go()
            return
        }
        if (taken == draftKey()) {
            if (draftMark() != drafting.kept || asksToLeave()) toDrafts(taken, snapshot())
        } else if (asksToLeave()) {
            val app = getApplication<Application>()
            asking = Asking.Confirm(app.getString(R.string.discard_q), {
                if (composing() != null) { dropDraft(); closeEditor() }
                go()
            }, app.getString(R.string.discard))
            return
        } else saveDraft()
        closeEditor()
        go()
    }

    /** Words whose editor is gone, or its place taken: into Drafts, over nothing. */
    private fun toDrafts(key: String, snap: JSONObject) {
        viewModelScope.launch {
            draftTurn.withLock {
                val failed = Core.failed(Core.draftAside(key, snap)) ?: return@withLock
                message = failed
                tryLater(null, key, snap)
            }
        }
    }

    /** What could not be kept before, now (in the drafts' turn). */
    private suspend fun keepUnsaved() {
        while (unsaved.isNotEmpty()) {
            val u = unsaved.first()
            val got = if (u.snap == null) Core.draftDrop(u.key) else Core.draftAside(u.key, u.snap)
            if (Core.failed(got) != null) return
            unsaved.remove(u)
        }
    }

    /** Thrown away: its draft too — unless the core never said what stands there: that one
     *  nobody has seen. */
    private fun dropDraft() {
        val key = draftKey()
        val ed = drafting
        ed.dropped = true
        viewModelScope.launch {
            draftTurn.withLock {
                if (ed.heard) Core.failed(Core.draftDrop(key))?.let {
                    message = it
                    tryLater(ed, key, null)
                }
            }
        }
    }

    private fun closeEditor() {
        places = places.filterNot { it is Place.Compose }
        clearEditor()
    }

    private fun openEditor(replyTo: PostItem?, parentId: String = "", quote: String = "",
                           edit: String = "", invite: Boolean = false, start: String? = null) {
        clearEditor()
        replyToId = null
        loadEditorFacts()
        composeText = replyTo?.let { if (it.handle.isNotBlank()) "@${it.handle} " else "" } ?: ""
        if (start != null) composeText = start
        composeInvite = invite
        // the draft kept for it (here, or from another device), or the reply's mentions
        val turn = ++composeTurn  // (a late answer for the editor opened before: not ours)
        val ed = drafting
        viewModelScope.launch {
            val d = draftTurn.withLock {
                keepUnsaved()
                Core.draftStart(replyTo?.sid ?: parentId, quote, edit, invite)
            }
            if (turn != composeTurn || composing() == null || Core.failed(d) != null) return@launch
            val restored = d.optBoolean("restored")
            // typed sooner than this came: the draft that was there goes aside, not over it
            // (saveDraft does it, at its first writing), and nothing here is put over them
            val typed = typedMark() != ed.opened
            if (!restored || !typed) ed.heard = true
            if (edit.isNotBlank()) {  // a correction: its words come back, the rest is the post's
                if (!restored || typed) return@launch
                composeText = str(d, "text")
                composeCw = str(d, "cw")
                composeCwOn = composeCw.isNotBlank() || cwAtStart()
                composeHint = str(d, "hint")
                editorOpened()
                return@launch
            }
            // all accounts in one: "From" starts at the account that got the post replied to
            if (composeFrom == null && !d.isNull("account")) composeFrom = str(d, "account")
            // who sees a reply: the core's word (post.reply_never_wider), whatever was typed
            // meanwhile; shown chosen — none lit looked like nothing was decided (31.10)
            // — but not the draft's own, when other words are there: the core decides then
            if (composeVisibility == null && !(typed && restored))
                str(d, "visibility").takeIf { it.isNotBlank() }?.let { composeVisibility = it }
            if (typed) return@launch
            // (blank is an answer too: post.reply_mentions = "none" starts a reply with nobody)
            // — but words the editor was opened with ("@them " to write to) stay
            if (start == null || restored) {
                composeText = str(d, "text")
                composeCursor = if (d.isNull("cursor")) -1 else d.optInt("cursor", -1)
            }
            editorOpened()
            if (!restored) return@launch
            str(d, "cw").takeIf { it.isNotBlank() }?.let { composeCw = it; composeCwOn = true }
            if (!d.isNull("language")) composeLang = str(d, "language")
            composeTitle = str(d, "title")
            composePictures = str(d, "pictures")
            composePicturesLabel = str(d, "pictures_label")
            composeSensitive = d.optBoolean("sensitive")
            d.optJSONObject("poll")?.let { pl ->
                val o = pl.optJSONArray("options") ?: JSONArray()
                pollOptions = (0 until o.length()).map { o.optString(it) }.ifEmpty { listOf("", "") }
                pollExpires = pl.optInt("expires_in", 86400)
                pollMultiple = pl.optBoolean("multiple")
                pollOn = true
            }
            composeHint = str(d, "hint")
            editorOpened()
        }
        // the core says, a draft's own first; till then nothing is sent as chosen ("")
        composeVisibility = null
        editorOpened()
        places = places + Place.Compose(replyTo)
    }

    /** Something to send: words, or pictures alone (Qt's rule, the server's too). */
    fun canSend() = composeText.isNotBlank() || attachments.any { it.token.isNotBlank() } ||
        (editId != null && attachments.isNotEmpty())

    fun send(altOk: Boolean = false, langOk: Boolean = false) {
        val p = place as? Place.Compose ?: return
        if (!canSend() || sending || uploading > 0) return
        val turn = composeTurn
        sendingTurn = turn
        sending = true
        val key = draftKey()
        val words = snapshot()
        val ed = drafting
        ed.sent = true
        // left meanwhile (Back, another editor): its words aren't on any screen
        fun left() = turn != composeTurn || composing() !== p
        viewModelScope.launch {
            val body = JSONObject().put("text", composeText)
            if (composeCwOn && composeCw.isNotBlank()) body.put("cw", composeCw)
            val edit = editId
            if (edit != null) {
                body.put("edit", edit)
                body.put("media_edit", JSONArray(attachments.filter { it.id.isNotBlank() }.map { a ->
                    JSONObject().put("id", a.id).put("alt", a.alt).also { o ->
                        a.focus?.let { o.put("focus", JSONArray(listOf(it.first, it.second))) } } }))
            } else {
                (p.replyTo?.sid ?: replyToId)?.let { body.put("reply_to", it) }
                composeVisibility?.let { body.put("visibility", it) }
                if (titleOn() && composeTitle.isNotBlank()) body.put("title", composeTitle.trim())
                if (composeLang.isNotBlank()) body.put("lang", composeLang)
                if (composePictures.isNotBlank()) body.put("pictures", composePictures)
                quoteId?.let { body.put("quote", it) }
                if (composeInvite) body.put("invite", true)
                val media = attachments.filter { it.token.isNotBlank() }
                if (media.isNotEmpty()) {
                    body.put("media", JSONArray(media.map { a ->
                        JSONObject().put("token", a.token).put("alt", a.alt).also { o ->
                            a.focus?.let { o.put("focus", JSONArray(listOf(it.first, it.second))) }
                            if (a.cover.isNotBlank()) o.put("cover", a.cover)
                        } }))
                    if (composeSensitive) body.put("sensitive", true)
                } else if (pollOn) {
                    val opts = pollOptions.map { it.trim() }.filter { it.isNotBlank() }
                    if (opts.size >= 2) body.put("poll", JSONObject().put("options", JSONArray(opts))
                        .put("expires_in", pollExpires).put("multiple", pollMultiple))
                }
                if (altOk) body.put("alt_ok", true)
                if (langOk) body.put("lang_ok", true)
                composeFrom?.let { body.put("account", it) }
                if (composeWhen.isNotBlank()) body.put("scheduled_at", composeWhen.replace("T", " "))
            }
            // a save on its way first: after the post it would come back; and a draft nobody
            // has seen yet aside: the core keeps these words under its name
            val unseen = draftTurn.withLock {
                val failed = if (ed.heard) null else Core.failed(Core.draftAside(key))
                if (failed == null) ed.heard = true
                failed
            }
            if (unseen != null) {  // it would be written over: not sent
                sending = false
                ed.sent = false
                message = unseen
                if (left() && !ed.dropped) toDrafts(key, words)
                return@launch
            }
            val got = Core.post(body)
            sending = false
            ed.sent = false
            Core.failed(got)?.let {
                message = it
                val at = str(got, "draft")
                // its editor still stands: the draft is that editor's again. Left, and the
                // core may never have had it (kept already: it stays as it is): into Drafts
                if (at.isNotBlank()) { if (!left()) draftTurn.withLock { Core.draftBack(at) } }
                else if (left() && !ed.dropped) toDrafts(key, words)
                return@launch
            }
            if (left() && (got.has("ask_alt") || got.has("ask_lang"))) {  // nobody to ask
                if (!ed.dropped) {
                    message = getApplication<Application>().getString(R.string.draft_shelved)
                    toDrafts(key, words)
                }
                return@launch
            }
            got.optJSONObject("ask_alt")?.let { a ->
                asking = Asking.Confirm(str(a, "text"), { send(altOk = true) }, str(a, "title"),
                    str(a, "send"), str(a, "describe"))
                return@launch
            }
            got.optJSONObject("ask_lang")?.let { a ->  // post.lang_check: another language?
                asking = Asking.Choose(str(a, "title"), str(a, "text"),
                    listOf("switch" to str(a, "switch"), "send" to str(a, "send")), "") { key, _ ->
                    if (key == "switch") composeLang = str(a, "lang")
                    send(altOk = true, langOk = true)
                }
                return@launch
            }
            str(got, "message").takeIf { it.isNotBlank() }?.let { message = it }
            if (got.optBoolean("edited")) {
                message = getApplication<Application>().getString(R.string.edited_done)
            }
            // its own editor closes — left meanwhile (Back, then a thread opened), the
            // answer closed whatever stood on top instead (24.11)
            if (place !== p) {
                places = places.filterNot { it === p }
                Core.refresh()
                return@launch
            }
            clearEditor()
            places = places.dropLast(1)
            (place as? Place.Thread)?.let {
                reloadThread(it.focus)
                // back in the thread: on what was just written, not at its top
                threadAimAt = got.optString("id").ifBlank { null } ?: p.replyTo?.sid
                threadOpening += 1
            }
            Core.refresh()
        }
    }

    /** The thread on screen: the topmost one among what is open (an editor may be over it). */
    private fun threadOnTop() = (places.lastOrNull { it is Place.Thread } as? Place.Thread)?.focus

    private suspend fun reloadThread(focus: String) {
        val got = Core.thread(focus)
        if (Core.failed(got) == null && threadOnTop() == focus) {
            threadPosts = lit(parsePosts(got.optJSONArray("posts")),
                              got.optBoolean("highlight_new"))
            threadHead = got.optJSONObject("head")
            // read as it opens, unless by hand — the core's decision (common/lane.py)
            got.optJSONArray("read_on_open")?.let { arr ->
                val now = (0 until arr.length()).map { arr.getString(it) }.toSet()
                markRead(threadPosts.filter { it.id in now || it.sid in now }.map { it.key },
                         inThread = true)
            }
        }
    }

    /** The head's "Follow": the thread followed, or left; the head says so at once. */
    fun toggleThreadSub() {
        val head = threadHead ?: return
        val focus = (place as? Place.Thread)?.focus ?: return
        viewModelScope.launch {
            val got = Core.threadAct(if (head.optBoolean("subscribed")) "unsub" else "sub",
                head.optString("sid"))
            message = Core.failed(got) ?: got.optString("message").ifBlank { null }
            reloadThread(focus)
        }
    }

    fun like(p: PostItem) {
        viewModelScope.launch {
            val got = Core.act("like", p.sid)
            Core.failed(got)?.let { message = it; return@launch }
            val now = parsePost(got)
            val swap = { x: PostItem ->
                if (x.sid == p.sid) x.copy(liked = now.liked, likes = now.likes) else x
            }
            swapEverywhere(swap)
        }
    }

    /** like / share / bookmark, toggled; the card takes what the server says now. */
    /** One of a kind at a time: a button tapped twice while its request is on its way
     *  asks once (two votes, a like and an unlike, "approve" twice — the second an error). */
    private val inflight = mutableSetOf<String>()
    private fun once(key: String, block: suspend () -> Unit) {
        if (!inflight.add(key)) return
        viewModelScope.launch { try { block() } finally { inflight.remove(key) } }
    }

    fun act(p: PostItem, action: String) {
        once("act:$action:${p.sid}") {
            val got = Core.act(action, p.sid)
            Core.failed(got)?.let { message = it; return@once }
            val now = parsePost(got)
            val swap = { x: PostItem ->
                if (x.sid == p.sid) x.copy(liked = now.liked, likes = now.likes, shared = now.shared,
                    shares = now.shares, bookmarked = now.bookmarked, dislikes = now.dislikes,
                    disliked = now.disliked) else x
            }
            swapEverywhere(swap)
        }
    }

    /** A card changed (★ ♻ 🔖, a vote): wherever it stands — the lane, the thread, a
     *  profile, a place's page. Only the lane and the thread took it, so on a profile
     *  the heart stayed grey and a second tap took the like back (31.10). */
    private fun swapEverywhere(swap: (PostItem) -> PostItem) {
        posts = posts.map(swap)
        threadPosts = threadPosts.map(swap)
        pages.keys.toList().forEach { k ->
            pages[k]?.let { v -> pages[k] = v.copy(rows = v.rows.map { r ->
                r.post?.let { r.copy(post = swap(it)) } ?: r }) }
        }
        profiles.keys.toList().forEach { k ->
            profiles[k]?.let { v -> profiles[k] = v.copy(posts = v.posts.map(swap)) }
        }
    }

    /** A card's ⋯: whether its thread is followed, its address. */
    suspend fun menuOf(p: PostItem): JSONObject = Core.menu(p.sid)

    fun threadAct(p: PostItem, action: String) {
        viewModelScope.launch {
            val got = Core.threadAct(action, p.sid)
            message = Core.failed(got) ?: got.optString("message").ifBlank { null }
        }
    }

    /** A link tapped in a post: a post my server knows opens as a thread, a person as
     *  their profile; else the browser. */
    fun openLink(url: String, openBrowser: (String) -> Unit) {
        // the program's own links (common/links.py): a thread, a person
        if (url.startsWith("fedtail:")) {
            val parts = url.removePrefix("fedtail:").split("/", limit = 2)
            val arg = parts.getOrNull(1).orEmpty()
            when (parts[0]) {
                "thread", "post" -> if (arg.isNotBlank()) openThread(arg)
                "threadnew" -> if (arg.isNotBlank()) openThread(arg, "first_unread")
                "account", "profile" -> if (arg.isNotBlank()) openProfile(arg)
                // the rest the windows' way (common/links.py): a #tag's place, a fediverse
                // address resolved here, a post's edits, its time…
                else -> runLink(url)
            }
            return
        }
        // a #tag (its server's /tags/name): the tag's place here, as the windows open it
        Regex("""^https?://[^/]+/tags/([^/?#]+)/?$""").find(url)?.let { m ->
            openPage("tag", java.net.URLDecoder.decode(m.groupValues[1], "UTF-8"))
            return
        }
        viewModelScope.launch {
            val got = Core.resolve(url)
            val id = got.optString("id")
            when {
                got.optString("found") == "thread" && id.isNotBlank() -> openThread(id)
                got.optString("found") == "account" && id.isNotBlank() -> openProfile(id)
                // a video or sound file: the own player, as an attachment (links_in_player)
                got.optString("found") == "media" ->
                    openMedia(listOf(MediaItem(got.optString("kind"), "", url, "", 0, 0)), 0)
                else -> openBrowser(url)
            }
        }
    }

    // ---- Point's command line (ui.command_line; off on the phone by default) --------------
    fun cmdChanged(text: String) {
        cmdText = text
    }

    /** The lines run before (the windows' ↑ ↓; here a list under the ↑ button). */
    suspend fun loadCmdHistory() {
        val got = Core.commandHistory()
        if (Core.failed(got) != null) return
        val arr = got.optJSONArray("lines") ?: return
        cmdHistory = (0 until arr.length()).map { arr.getString(it) }.reversed().take(20)
    }

    suspend fun cmdPreview(text: String) {
        val got = Core.commandPreview(text)
        cmdHint = if (Core.failed(got) == null) got.optString("text") else ""
    }

    fun putAlias(alias: String) {
        if (!commandLine || alias.isBlank()) return
        val rest = cmdText.replace(Regex("^#\\S+\\s*"), "")
        cmdText = "#$alias " + rest
    }

    fun runCommand(confirmed: Boolean = false) {
        val line = cmdText
        if (line.isBlank() || cmdBusy) return
        cmdBusy = true
        cmdConfirm = null
        viewModelScope.launch {
            val got = Core.command(line, confirmed)
            cmdBusy = false
            Core.failed(got)?.let { message = it; return@launch }
            got.optString("confirm").takeIf { it.isNotBlank() }?.let { cmdConfirm = it; return@launch }
            if (got.optBoolean("ok")) {
                cmdText = ""
                cmdHint = ""
            }
            got.optString("message").takeIf { it.isNotBlank() }?.let { message = it }
            // a thread, and a profile too ("@name" opened nothing here: only a thread was
            // looked for, 23.11) — whatever the command says to open, as a link's answer
            got.optJSONObject("open")?.let { openThing(it) }
            loadCmdHistory()
            Core.refresh()
        }
    }

    // ---- the config, edited here ---------------------------------------------------------
    fun openConfig() {
        configError = null
        places = places + Place.Config
        viewModelScope.launch {
            val got = Core.configText()
            Core.failed(got)?.let { configError = it; return@launch }
            configText = got.optString("text")
        }
    }

    // ---- the self-check (dev builds): this phone, this account, read-only ---------------
    data class Check(val name: String, val ok: Boolean?, val ms: Int, val detail: String)

    var checks by mutableStateOf(listOf<Check>())
    var checking by mutableStateOf(false)

    fun openSelfCheck() {
        places = places + Place.SelfCheck
    }

    fun runSelfCheck() {
        if (checking) return
        checking = true
        viewModelScope.launch {
            val names = Core.selfcheckSteps()
            checks = (0 until names.length()).map { Check(names.getString(it), null, 0, "") }
            for (i in checks.indices) {
                val r = Core.selfcheckStep(checks[i].name)
                checks = checks.toMutableList().also {
                    it[i] = Check(r.optString("name"), r.optBoolean("ok"), r.optInt("ms"),
                        r.optString("detail"))
                }
            }
            checking = false
        }
    }

    /** ⋮ → "Send a report": the desktop's bug report (logs, config, the phone; never the
     *  token or the database) to a messenger or mail — in every build, not only beside
     *  the dev builds' self-check: a released app had no way to hand its logs over. */
    fun shareReport(device: JSONObject) {
        message = getApplication<Application>().getString(R.string.report_making)
        viewModelScope.launch {
            val got = Core.selfcheckReport(JSONArray(), device)
            Core.failed(got)?.let { message = it; return@launch }
            shareFile(got.optString("path"))
        }
    }

    /** The report (the desktop's bug report + the steps) → its file, to hand over. */
    fun selfCheckReport(device: JSONObject, share: (String) -> Unit) {
        viewModelScope.launch {
            val results = JSONArray()
            checks.forEach {
                results.put(JSONObject().put("name", it.name).put("ok", it.ok == true)
                    .put("ms", it.ms).put("detail", it.detail))
            }
            val got = Core.selfcheckReport(results, device)
            Core.failed(got)?.let { message = it; return@launch }
            share(got.optString("path"))
        }
    }

    // ---- the settings page: the config's options, written into the file one by one ------
    var settingsQuery = "" // what the page's search starts with ("pinned" from "change")

    fun openSettings(query: String = "") {
        settingsQuery = query
        places = places + Place.Settings
        viewModelScope.launch { loadSettings() }
    }

    private suspend fun loadSettings() {
        val got = Core.settings()
        Core.failed(got)?.let { message = it; return }
        val first = settingsLevels.isEmpty() // opens at ui.settings_advanced, then the switch's
        val levels = got.optJSONArray("levels") ?: JSONArray()
        settingsLevels = (0 until levels.length()).map { i ->
            val pair = levels.getJSONArray(i)
            pair.optString(0) to pair.optString(1)
        }
        settingsLevelTip = got.optString("level_tip")
        settingsAdvancedMark = got.optString("advanced_mark")
        if (first) settingsLevel = got.optString("level", "main")
        settingsNews = if (got.optInt("news") > 0) got.optString("news_button") else ""
        val looks = got.optJSONArray("looks") ?: JSONArray()
        settingsLooks = (0 until looks.length()).map { i ->
            val pair = looks.getJSONArray(i)
            pair.optString(0) to pair.optString(1)
        }
        settingsLook = got.optString("look")
        settingsLookLabel = got.optString("look_label")
        settingsMain = chaptersOf(got.optJSONArray("main"))
        settingsAdvanced = chaptersOf(got.optJSONArray("advanced"))
    }

    private fun chaptersOf(chs: JSONArray?): List<SettingsChapter> {
        val all = chs ?: JSONArray()
        return (0 until all.length()).map { i ->
            val c = all.getJSONObject(i)
            val opts = c.optJSONArray("options") ?: JSONArray()
            SettingsChapter(c.optString("title"), (0 until opts.length()).map { j ->
                val o = opts.getJSONObject(j)
                val ch = o.optJSONArray("choices") ?: JSONArray()
                Setting(o.optString("section"), o.optString("key"), o.optString("kind"),
                    o.optString("title"), o.optString("about"),
                    jsonText(o.opt("value")), jsonText(o.opt("default")),
                    (0 until ch.length()).map { k ->
                        val pair = ch.getJSONArray(k)
                        jsonText(pair.opt(0)) to pair.optString(1)
                    },
                    o.optBoolean("changed"), o.optString("group"))
            }, c.optBoolean("looks"))
        }
    }

    /** "Add the new options": what this version brought, written into config.toml with
     *  their explanations (--update-config: no terminal on a phone). */
    fun updateConfig() {
        viewModelScope.launch {
            val got = Core.settingsUpdate()
            Core.failed(got)?.let { message = it; return@launch }
            message = got.optString("message")
            loadSettings()
        }
    }

    /** A look: its keys into the file at once (the page's options are read again). */
    fun applyLook(name: String) {
        viewModelScope.launch {
            val got = Core.settingsLook(name)
            Core.failed(got)?.let { message = it; return@launch }
            message = got.optString("message")
            loadSettings()
        }
    }

    /** One option into the file (checked there first); the page shows what it is now. */
    fun setSetting(opt: Setting, json: String) {
        viewModelScope.launch {
            val got = Core.settingSet(opt.section, opt.key, json)
            Core.failed(got)?.let { message = it; return@launch }
            val now = jsonText(got.opt("value"))
            val changed = got.optBoolean("changed")
            val update = { all: List<SettingsChapter> ->
                all.map { c ->
                    c.copy(options = c.options.map {
                        if (it.section == opt.section && it.key == opt.key)
                            it.copy(value = now, changed = changed) else it
                    })
                }
            }
            settingsMain = update(settingsMain)
            settingsAdvanced = update(settingsAdvanced)
        }
    }

    /** Leaving the page: what changed takes effect — the core made anew, once. */
    private fun applySettings() {
        viewModelScope.launch {
            val got = Core.settingsApply()
            if (got.optBoolean("restarted")) restartScreens()
        }
    }

    /** ui.language for the app's own words too (the core's follow the file): Android 13+
     *  sets the app's language and draws it anew; Android 12 can't — it says when. */
    private fun language(code: String) {
        val was = languageSet
        languageSet = code
        val want = if (code.isBlank() || code == "auto") LocaleList.getEmptyLocaleList()
            else LocaleList.forLanguageTags(code)
        val app = getApplication<Application>()
        if (Build.VERSION.SDK_INT >= 33) {
            val lm = app.getSystemService(LocaleManager::class.java) ?: return
            if (lm.applicationLocales != want) lm.applicationLocales = want
        } else if (was != null && was != code) {  // changed in Settings just now
            message = app.getString(R.string.language_after_restart)
        }
    }

    private var languageSet: String? = null

    private suspend fun restartScreens() {
        editorFacts = null
        watcher?.cancel()
        version = -1
        places = emptyList()
        current = null
        screen = Screen.Starting
        watchStage()
        afterStart()
    }

    fun saveConfig() {
        if (saving) return
        saving = true
        viewModelScope.launch {
            val got = Core.configSave(configText)
            saving = false
            Core.failed(got)?.let { configError = it; return@launch }
            configError = null
            restartScreens() // the core was made anew with the file: open everything again
        }
    }

    // ---- sync with the other devices -----------------------------------------------------
    fun openSync() {
        // the place every interface draws (common/syncplace.py): where, the login, the key
        // — taken from another device, or out of the journal with its password
        openPage("sync")
    }

    // ---- every place of the windows' ≡ menu, profiles, the ⋯ menu: the core's answers ----
    /** Opens links in the browser (the activity sets it: App()). */
    var browse: (String) -> Unit = {}
    var shareFile: (String) -> Unit = {}  // the system's share sheet (MainActivity)
    var asking by mutableStateOf<Asking?>(null)
    var placeMenu by mutableStateOf(listOf<Pair<String, String>>())
    val pages = mutableStateMapOf<Place.Page, PageView>()
    val profiles = mutableStateMapOf<Place.Profile, ProfileView>()

    private fun push(p: Place) {
        places = places + p
    }

    fun openPlacesMenu() {
        if (place != Place.Menu) push(Place.Menu)
        viewModelScope.launch {
            val arr = Core.places()
            placeMenu = (0 until arr.length()).map {
                val o = arr.getJSONObject(it)
                o.optString("name") to o.optString("title")
            }
        }
    }

    /** A lane's rule in the lane editor; a lane that isn't a rule of its own (a list's, a
     *  tag group's: "list:…", "tags:…") — the editor's list of every lane. */
    fun editLane(name: String) {
        if (':' in name) openPage("lanes") else openPage("lane", name)
    }

    /** A place: pushed over what is open (a tab or the next rows of the same place: in its stead). */
    fun openPage(name: String, arg: String = "", tab: String = "", cursor: String = "") {
        val top = place
        if (top is Place.Page && top.name == name && top.arg == arg && cursor.isNotBlank()) {
            moreRows(top, tab, cursor)
            return
        }
        val p = Place.Page(name, arg, tab)
        if (name == "help") helpAhead = emptyList()  // a new way through the help
        places = if (top is Place.Page && top.name == name && top.arg == arg) places.dropLast(1) + p
                 else places + p
        viewModelScope.launch { loadPage(p) }
    }

    private suspend fun loadPage(p: Place.Page) {
        val got = Core.page(p.name, p.arg, p.tab, p.cursor)
        Core.failed(got)?.let { message = it; if (place == p && pages[p] == null) back(); return }
        pages[p] = parsePageView(got)
    }

    /** "More": the place's next rows, under those shown. */
    private fun moreRows(p: Place.Page, tab: String, cursor: String) {
        viewModelScope.launch {
            val got = Core.page(p.name, p.arg, tab.ifBlank { p.tab }, cursor)
            Core.failed(got)?.let { message = it; return@launch }
            val next = parsePageView(got)
            val now = pages[p]
            pages[p] = if (now == null) next else now.copy(rows = now.rows + next.rows, more = next.more)
        }
    }

    /** ⟳ over a thread, a place, a profile: a round at the server, and this asked anew —
     *  the list keeps its place (by its items' keys), whatever comes. */
    fun refreshTop() {
        viewModelScope.launch { Core.refresh() }
        reloadTop()
    }

    fun reloadTop() {
        when (val p = place) {
            is Place.Page -> viewModelScope.launch { loadPage(p) }
            is Place.Profile -> viewModelScope.launch { loadProfile(p) }
            is Place.Thread -> viewModelScope.launch { reloadThread(p.focus) }
            else -> {}
        }
    }

    /** A place's button with its form's values; what it says to do then — done (handle()). */
    fun pageAct(b: PlaceButton, values: JSONObject?, confirmed: Boolean = false, answer: String? = null) {
        // Drafts → Open: the core puts the draft in the open editor's place, or opens the
        // thread it answers — that editor is left first (kept, or asked about)
        val drafts = b.act.firstOrNull() == "drafts"
        if (drafts && b.act.getOrNull(1) == "open" && composing() != null) {
            leaveEditor { pageAct(b, values, confirmed, answer) }
            return
        }
        once("page:${b.act}:$confirmed:$answer") {
            val got = if (drafts) draftTurn.withLock { Core.placeAct(b.act, confirmed, values, answer) }
                      else Core.placeAct(b.act, confirmed, values, answer)
            handle(got) { c, _, a -> pageAct(b, values, c || confirmed, a ?: answer) }
            loadHub()
        }
    }

    fun openProfile(id: String, show: String? = null) {
        if (id.isBlank()) return
        val p = Place.Profile(id, show)
        val top = place
        places = if (top is Place.Profile && top.id == id) places.dropLast(1) + p else places + p
        viewModelScope.launch { loadProfile(p) }
    }

    private suspend fun loadProfile(p: Place.Profile) {
        val got = Core.account(p.id, p.show)
        Core.failed(got)?.let { message = it; if (place == p && profiles[p] == null) back(); return }
        profiles[p] = parseProfile(got)
    }

    fun profileAct(id: String, key: String, answer: String? = null, confirmed: Boolean = false,
                   chosen: JSONObject? = null) {
        once("profile:$id:$key:$confirmed:$answer:${chosen != null}") {
            val got = Core.profileAct(id, key, answer, confirmed, chosen)
            handle(got) { c, ch, a -> profileAct(id, key, a ?: answer, c || confirmed, ch ?: chosen) }
        }
    }

    /** A card's ⋯ as the windows have it (common/actions.menu). */
    suspend fun postMenu(p: PostItem): JSONObject = Core.postMenu(p.sid, sheet = true,
        // what stands under the card (and what the sheet's grid and a tap offer anyway):
        // the rest of a post's actions the menu lists, when the lane took them off the row
        row = (p.buttons + listOf("reply", "boost", "thread")).joinToString(","))

    /** A fedtail: link of the ⋯ menu (edit, delete, mute, report…), done the windows' way. */
    fun runLink(url: String, confirmed: Boolean = false, chosen: JSONObject? = null) {
        viewModelScope.launch {
            // the cards on screen: "read up to here" is counted by the core, by time
            val shown = (if (place is Place.Thread) threadPosts else posts).map { it.id }
            val got = Core.link(url, confirmed, chosen, shown)
            handle(got) { c, ch, _ -> runLink(url, c || confirmed, ch ?: chosen) }
        }
    }

    /** What the core said to do: ask first (and run again with the answer), open, write, copy. */
    private suspend fun handle(got: JSONObject, again: (Boolean, JSONObject?, String?) -> Unit) {
        Core.failed(got)?.let { message = it; return }
        got.optString("confirm").takeIf { it.isNotBlank() }?.let {
            asking = Asking.Confirm(it, { again(true, null, null) })
            return
        }
        got.optJSONObject("choose")?.let { c ->
            val opts = c.optJSONArray("options") ?: JSONArray()
            asking = Asking.Choose(str(c, "title"), str(c, "text"),
                (0 until opts.length()).map { i ->
                    val o = opts.getJSONObject(i)
                    jsonText(o.opt("key")) to o.optString("label")
                }, str(c, "check")) { key, ticked ->
                again(false, JSONObject().put("key", JSONObject("{\"k\":$key}").opt("k"))
                    .put("ticked", ticked), null)
            }
            return
        }
        got.optJSONObject("ask")?.let { a ->
            asking = Asking.Text(str(a, "title"), str(a, "question"), str(a, "text")) {
                again(false, null, it)
            }
            return
        }
        if (got.optBoolean("reload")) {
            got.optString("message").takeIf { it.isNotBlank() }?.let { message = it }
            restartScreens()
            return
        }
        str(got, "copy").takeIf { it.isNotBlank() }?.let { copy(it) }
        str(got, "alias").takeIf { it.isNotBlank() }?.let { putAlias(it) }
        got.optJSONArray("read")?.let { arr -> paintRead((0 until arr.length()).map { arr.getString(it) }) }
        str(got, "message").takeIf { it.isNotBlank() }?.let { message = it }
        got.optJSONObject("compose")?.let { composeFrom(it) }
        got.optJSONObject("open")?.let { openThing(it) }
        if (got.optBoolean("refresh")) {
            if (got.optJSONObject("open") == null && got.optJSONObject("compose") == null) reloadTop()
            current?.let { loadLane(it, keep = true) }
        }
    }

    private fun openThing(o: JSONObject) {
        when {
            str(o, "thread").isNotBlank() ->
                openThread(str(o, "thread"), str(o, "at").ifBlank { "post" })
            str(o, "account").isNotBlank() -> openProfile(str(o, "account"))
            str(o, "page") == "settings" ->  // its own screen, not the place's form
                openSettings(str(o, "arg").ifBlank { str(o, "tab") })
            o.has("page") -> {
                val pg = o.opt("page")
                if (pg is JSONArray) openPage(pg.optString(0), pg.optString(1))
                else openPage(str(o, "page"), str(o, "arg"), str(o, "tab"), str(o, "cursor"))
            }
            str(o, "url").isNotBlank() -> browse(str(o, "url"))
            str(o, "file").isNotBlank() -> openConfig()
            o.optBoolean("back") -> back()
        }
    }

    private fun copy(text: String) {
        val cm = getApplication<Application>().getSystemService(ClipboardManager::class.java)
        cm?.setPrimaryClip(ClipData.newPlainText("fedtail", text))
        message = getApplication<Application>().getString(R.string.copied)
    }

    /** "Read up to here": this post and everything older in the lane. */
    /** Marked read by the core ("read up to here"): the cards say so, nothing sent again. */
    private fun paintRead(ids: List<String>) {
        val done = ids.toSet()
        val seen = { p: PostItem -> if (p.id in done || p.sid in done) p.copy(unread = false) else p }
        posts = posts.map(seen)
        threadPosts = threadPosts.map(seen)
    }

    /** A poll answered: the card as it is now, wherever it shows. */
    fun vote(p: PostItem, choices: List<Int>) {
        if (choices.isEmpty()) return
        once("vote:${p.sid}") {
            val got = Core.vote(p.sid, choices)
            Core.failed(got)?.let { message = it; return@once }
            val now = parsePost(got)
            val swap = { x: PostItem ->
                if (x.sid == p.sid) x.withPollOf(now) else x
            }
            swapEverywhere(swap)
        }
    }

    // ---- the editor: words, a warning, the language, pictures, a poll; an edit, a quote --
    var composeCw by mutableStateOf("")
    var composeTitle by mutableStateOf("")  // Friendica: the post's title

    /** Does the account take a title (the core's word: caps "title")? */
    fun titleOn(): Boolean = editorFacts?.optBoolean("title") ?: false

    /** My circles as extra visibilities (Friendica): (value, "Circle: name"); none — []. */
    fun circles(): List<Pair<String, String>> {
        val arr = editorFacts?.optJSONArray("circles") ?: return emptyList()
        return (0 until arr.length()).map { arr.getJSONArray(it) }.map { it.optString(0) to it.optString(1) }
    }
    var composeCwOn by mutableStateOf(false)
    var composeLang by mutableStateOf("")
    /** This post's pictures (post.picture_presets): a preset's name, one's own
     *  ("jpeg 70 480"), "" — as set; the settings untouched (a tester, 100). */
    var composePictures by mutableStateOf("")
    var composePicturesLabel by mutableStateOf("")
    var composeSensitive by mutableStateOf(false)
    var attachments by mutableStateOf(listOf<Attachment>())
    var uploading by mutableStateOf(0)
    var editId by mutableStateOf<String?>(null)
    var quoteId by mutableStateOf<String?>(null)
    var quoteOf by mutableStateOf("")
    var pollOn by mutableStateOf(false)
    var pollOptions by mutableStateOf(listOf("", ""))
    var pollMultiple by mutableStateOf(false)
    var pollExpires by mutableStateOf(86400)
    var editorFacts by mutableStateOf<JSONObject?>(null)

    /** Where the formatting buttons stand: "left", "right", "top", "bottom" ("" — none). */
    fun formatPlace(): String = editorFacts?.optString("format_place") ?: ""

    /** The editor's formatting buttons (post.format_bar): (name, face, tooltip); none — []. */
    fun formatBar(): List<Triple<String, String, String>> {
        val arr = editorFacts?.optJSONArray("format_bar") ?: return emptyList()
        return (0 until arr.length()).map {
            val o = arr.getJSONObject(it)
            Triple(o.optString("name"), o.optString("face"), o.optString("tip"))
        }
    }
    var composeFrom by mutableStateOf<String?>(null) // all accounts in one: whose post
    var composeWhen by mutableStateOf("")       // "2026-10-26T09:30": send then (local time)
    var composeHint by mutableStateOf("")       // "draft restored", "draft saved"
    var previewing by mutableStateOf<JSONObject?>(null)
    private var discarded = false

    /** The draft's name, as the core's (common/compose.draft_key). */
    fun draftKey(): String {
        val p = composing()
        return when {
            editId != null -> "edit:$editId"
            quoteId != null -> "quote:$quoteId"
            composeInvite -> "invite:${p?.replyTo?.sid ?: replyToId ?: ""}"
            p?.replyTo != null -> "reply:${p.replyTo.sid}"
            replyToId != null -> "reply:$replyToId"
            else -> "new"
        }
    }

    private fun snapshot() = JSONObject().put("text", composeText)
        .put("cw", if (composeCwOn) composeCw else "")
        .put("visibility", composeVisibility ?: "")  // "": the core decides (a reply)
        .put("language", composeLang.ifBlank { JSONObject.NULL })
        .put("pictures", composePictures)
        .put("title", if (titleOn()) composeTitle else "")
        .put("sensitive", composeSensitive)
        .put("poll", if (pollOn) JSONObject().put("options", JSONArray(pollOptions))
            .put("expires_in", pollExpires).put("multiple", pollMultiple) else JSONObject.NULL)

    /** The editor's state, to tell whether anything was changed in it (a correction's
     *  language is nobody's word: it comes with the settings). */
    private fun draftMark() = snapshot().also { if (editId != null) it.remove("language") }.toString()

    /** The words typed before the names a reply starts with are left out, as the windows do. */
    private fun editorHolds() = composeText.replace(Regex("^(\\s*@\\S+)+"), "").isNotBlank() ||
        (composeCwOn && composeCw.isNotBlank()) || composeTitle.isNotBlank() ||
        attachments.isNotEmpty() || (pollOn && pollOptions.any { it.isNotBlank() })

    /** What the reader made of the editor — the title and the pictures too, which no draft
     *  of the phone's keeps. */
    private fun typedMark() = listOf(composeText, if (composeCwOn) composeCw else "",
        composeTitle, if (pollOn) pollOptions else null, attachments).toString()

    /** The editor is as it was opened now: nothing to keep, nothing to ask about. */
    private fun editorOpened() {
        drafting.kept = draftMark()
        drafting.opened = typedMark()
    }

    /** Nothing is kept (post.drafts_autosave off) and something was typed since it opened? */
    private fun asksToLeave() = editorFacts?.optBoolean("autosave", true) != true &&
        !sendingThis() && !discarded && typedMark() != drafting.opened && editorHolds()

    /** Kept as it is now (post.drafts_autosave), or gone when emptied; nothing changed —
     *  nothing written: a draft kept for this post isn't written over by its opening. */
    fun saveDraft() {
        if (composing() == null || discarded || sendingThis()) return
        val mark = draftMark()
        val ed = drafting
        if (mark == ed.kept) return
        ed.kept = mark
        val key = draftKey()
        val snap = snapshot()
        viewModelScope.launch {
            draftTurn.withLock {
                keepUnsaved()
                var failed: String? = null
                if (!ed.heard) {  // typed before the core said what is there: that goes aside
                    failed = Core.failed(Core.draftAside(key))
                    if (failed == null) ed.heard = true
                }
                val got = if (failed == null) Core.draftSave(key, snap) else null
                failed = failed ?: got?.let { Core.failed(it) }
                if (failed != null) {
                    message = failed
                    if (ed === drafting && composing() != null) ed.kept = ""  // tried again
                    else if (!ed.dropped && !ed.sent) tryLater(ed, key, snap)
                } else if (ed === drafting) composeHint = str(got!!, "hint")
            }
        }
    }

    /** "New draft" (a new post only): kept as it is, set aside in Drafts by the core, the
     *  editor clean. */
    fun shelveDraft() {
        if (place !is Place.Compose || sendingThis()) return
        val key = draftKey()
        val snap = snapshot()
        val turn = composeTurn
        val ed = drafting
        discarded = true  // nothing empty is saved over while it is cleared
        viewModelScope.launch {
            val got = draftTurn.withLock {
                val aside = if (ed.heard) null else Core.draftAside(key)  // one not seen yet
                if (aside != null && Core.failed(aside) != null) aside else Core.draftShelve(key, snap)
            }
            if (turn != composeTurn || composing() == null) {  // left, or another editor there
                if (Core.failed(got) != null && !ed.dropped) toDrafts(key, snap)
                return@launch
            }
            val failed = Core.failed(got)
            if (failed != null) { message = failed; discarded = false; return@launch }
            if (got.isNull("key") && composeText.isNotBlank()) {  // not kept: not cleared
                discarded = false
                return@launch
            }
            clearEditor()
            composeVisibility = defaultVisibility
            editorOpened()
            composeHint = if (got.isNull("key")) ""
                else getApplication<Application>().getString(R.string.draft_shelved)
            countDrafts()
        }
    }

    /** "Drafts (N)" in the editor: the drafts waiting besides this one — the core counts
     *  them and words the chip; "" — none, no chip. */
    var draftsLabel by mutableStateOf("")

    fun countDrafts() {
        if (place !is Place.Compose) return
        val key = draftKey()
        viewModelScope.launch {
            val got = Core.draftsWaiting(key)
            draftsLabel = if (Core.failed(got) == null && got.optInt("n") > 0)
                got.optString("label") else ""
        }
    }

    /** Is "New draft" on offer here: the core's word (a new post, Drafts on). */
    suspend fun shelvable(): Boolean {
        val key = draftKey()
        if (key != "new") return false
        val got = Core.draftShelvable(key)
        return Core.failed(got) == null && got.optBoolean("shelvable")
    }

    /** "Discard": the text and its draft gone, after the question. */
    fun discard(sure: Boolean = false) {
        if (!sure) {
            val app = getApplication<Application>()
            asking = Asking.Confirm(app.getString(R.string.discard_q), { discard(true) },
                app.getString(R.string.discard))
            return
        }
        if (composing() == null) return
        dropDraft()
        closeEditor()
    }

    /** The post as it will read: the core's preview (Qt's), to send from there. */
    fun preview() {
        viewModelScope.launch {
            val body = JSONObject().put("text", composeText)
                .put("cw", if (composeCwOn) composeCw else "")
                .put("media", attachments.size)
            val got = Core.preview(body)
            Core.failed(got)?.let { message = it; return@launch }
            previewing = got
        }
    }

    /** Whom a post may go from (all accounts in one window): (key, "from @x@server"). */
    fun fromAccounts(): List<Pair<String, String>> {
        val arr = editorFacts?.optJSONArray("accounts") ?: return emptyList()
        return (0 until arr.length()).map { arr.getJSONArray(it) }.map { it.optString(0) to it.optString(1) }
    }

    private fun clearEditor() {
        composeTurn += 1
        drafting = Drafting()
        composeText = ""
        composeCursor = -1
        composeCw = ""
        composeTitle = ""
        composeCwOn = cwAtStart()  // post.cw_field: the warning's field open from the start
        composeLang = editorFacts?.optString("language") ?: ""
        composePictures = ""
        composePicturesLabel = ""
        composeSensitive = false
        attachments = emptyList()
        editId = null
        quoteId = null
        quoteOf = ""
        pollOn = false
        pollOptions = listOf("", "")
        pollMultiple = false
        pollExpires = 86400
        composeFrom = null
        composeWhen = ""
        composeHint = ""
        previewing = null
        discarded = false
    }

    private fun loadEditorFacts() {
        if (editorFacts != null) return
        viewModelScope.launch {
            val got = Core.editor()
            if (Core.failed(got) == null) {
                editorFacts = got
                val same = draftMark() == drafting.kept
                if (composeLang.isBlank()) composeLang = got.optString("language")
                if (same) drafting.kept = draftMark()  // the settings' language, not a word typed
                if (composeText.isBlank() && composeCw.isBlank()) composeCwOn = cwAtStart()
            }
        }
    }

    // what the editor says under the text as it is typed: a chain's parts, the #CamelCase
    // hint for screen readers (web compose_check, the windows' counter)
    var composeHints by mutableStateOf("")
    var composeNewcomers by mutableStateOf("") // "⚠ @eve wasn't in this private talk"
    var composeCounted by mutableStateOf<Triple<String, String, Int>?>(null) // (text, cw, n)
    // post.char_counter: whether the count shows, as the core said at the last check (null —
    // not asked yet), and the line it says over the limit when the count itself is not shown
    var composeShown by mutableStateOf<Boolean?>(null)
    var composeOver by mutableStateOf("")

    suspend fun checkCompose() {
        val body = JSONObject().put("text", composeText)
            .put("cw", if (composeCwOn) composeCw else "")
        // a reply in a private talk: someone typed in who wasn't in it (feeds.md §11, 5)
        val answered = (places.lastOrNull { it is Place.Compose } as? Place.Compose)?.replyTo
        (answered?.sid ?: replyToId)?.let { body.put("reply_to", it) }
        // a reply's own visibility is the core's call at sending: a private one stays so
        (composeVisibility ?: answered?.visibility?.takeIf { it.isNotBlank() })
            ?.let { body.put("visibility", it) }
        composeFrom?.let { body.put("account", it) }
        val got = Core.composeCheck(body)
        if (Core.failed(got) != null) return
        composeNewcomers = got.optString("newcomers")
        composeShown = if (got.has("counter")) got.optBoolean("counter") else null
        composeOver = got.optString("over_line")
        // the windows' count (a chain: its longest part, each counted on its own)
        composeCounted = if (got.has("n")) Triple(composeText, composeCw, got.optInt("n")) else null
        composeHints = listOf(got.optString("chain"), got.optString("camel"))
            .filter { it.isNotBlank() }.joinToString("\n")
    }

    /** "Another language…": a code the editor lists from then on; picked at once. */
    fun addLanguage(code: String) {
        viewModelScope.launch {
            val got = Core.addLanguage(code.trim())
            Core.failed(got)?.let { message = it; return@launch }
            composeLang = got.optString("code")
            loadEditorFacts()
        }
    }

    /** The editor's Pictures: [(choice, words)] — "as set" first, then the presets;
     *  "One's own…" apart (picturesOwnWords). */
    fun pictureMenu(): List<Pair<String, String>> {
        val arr = editorFacts?.optJSONArray("pictures") ?: return emptyList()
        return (0 until arr.length()).map { arr.getJSONArray(it) }
            .filterNot { it.optString(0).startsWith("\u0000") }
            .map { it.optString(0) to it.optString(1) }
    }

    fun picturesOwnWords(): String? {
        val arr = editorFacts?.optJSONArray("pictures") ?: return null
        return (0 until arr.length()).map { arr.getJSONArray(it) }
            .firstOrNull { it.optString(0).startsWith("\u0000") }?.optString(1)
    }

    fun picturesQuestion(): String = editorFacts?.optString("pictures_own_q") ?: ""

    /** "Pictures: as set" — the chip's words for the choice now. */
    fun picturesWords(): String {
        val name = pictureMenu().firstOrNull { it.first == composePictures }?.second
            ?: composePicturesLabel.ifBlank { composePictures }
        return (editorFacts?.optString("pictures_title") ?: "{name}").replace("{name}", name)
    }

    fun setPictures(choice: String, label: String = "") {
        composePictures = choice
        composePicturesLabel = label
    }

    /** "One's own…": checked by the core (common/compose.picture_choice). */
    fun ownPictures(text: String) {
        viewModelScope.launch {
            val got = Core.picturesChoice(text)
            Core.failed(got)?.let { message = it; return@launch }
            setPictures(got.optString("choice"), got.optString("label"))
        }
    }

    /** The words of "Another language…" (its row in the list, "\u0000other"). */
    fun otherLanguageWords(): String? {
        val arr = editorFacts?.optJSONArray("languages") ?: return null
        return (0 until arr.length()).map { arr.getJSONArray(it) }
            .firstOrNull { it.optString(0).startsWith("\u0000") }?.optString(1)
    }

    /** The languages to pick from: (code, words), "" — the default. */
    fun languages(): List<Pair<String, String>> {
        val arr = editorFacts?.optJSONArray("languages") ?: return emptyList()
        return (0 until arr.length()).map { arr.getJSONArray(it) }
            .map { it.optString(0) to it.optString(1) }
            .filter { !it.first.startsWith("\u0000") } // "another language…": not here yet
    }

    fun pollLengths(): List<Pair<Int, String>> {
        val arr = editorFacts?.optJSONArray("poll_lengths") ?: return emptyList()
        return (0 until arr.length()).map { arr.getJSONArray(it) }.map { it.optInt(0) to it.optString(1) }
    }

    fun maxMedia(): Int = editorFacts?.optInt("max_media", 4) ?: 4
    // the windows' editor switches, as the core says them (web/server.py editor_facts)
    fun autosaveMs(): Long = (editorFacts?.optLong("autosave_ms", 700L) ?: 700L).coerceAtLeast(100L)
    // post.editor_parts: is this control of the editor drawn (the core's list; before the
    // facts are here, all of them)
    fun editorOn(word: String): Boolean {
        val arr = editorFacts?.optJSONArray("parts") ?: return true
        return (0 until arr.length()).any { arr.optString(it) == word }
    }
    // post.char_counter: the count by the text (the core's say after a check, till then "always")
    fun counterShown(): Boolean = composeShown
        ?: ((editorFacts?.optString("char_counter", "always") ?: "always") == "always")
    fun previewOn(): Boolean = editorFacts?.optBoolean("preview", true) ?: true
    fun scheduleOn(): Boolean = editorFacts?.optBoolean("schedule", true) ?: true
    private fun cwAtStart(): Boolean = editorFacts?.optBoolean("cw_field") ?: false
    fun maxOptions(): Int = editorFacts?.optInt("max_options", 4) ?: 4
    // the server's limit — of the account it goes from, all accounts in one (08.11)
    fun charLimit(): Int {
        val facts = editorFacts ?: return 500
        val from = composeFrom
        val own = facts.optJSONObject("limits")
        return if (from != null && own != null && own.has(from)) own.optInt(from, 500)
               else facts.optInt("limit", 500)
    }

    /** The editor as a link asked: my post to correct, a quote, a reply, a redraft. */
    private fun composeFrom(c: JSONObject) {
        val to = str(c, "reply_to")
        leaveEditor(taken = when {
            str(c, "edit").isNotBlank() -> "edit:${str(c, "edit")}"
            str(c, "quote").isNotBlank() -> "quote:${str(c, "quote")}"
            to.isNotBlank() -> if (c.optBoolean("invite")) "invite:$to" else "reply:$to"
            else -> "new"
        }) { fillEditor(c) }
    }

    private fun fillEditor(c: JSONObject) {
        val parentId = str(c, "reply_to")
        val parent = if (parentId.isBlank()) null else (posts + threadPosts)
            .firstOrNull { it.sid == parentId || it.id == parentId }
        val text = str(c, "text").takeIf { it.isNotBlank() }
        openEditor(parent, parentId, str(c, "quote"), str(c, "edit"), c.optBoolean("invite"), text)
        if (parent == null && parentId.isNotBlank()) replyToId = parentId
        str(c, "cw").takeIf { it.isNotBlank() }?.let { composeCw = it; composeCwOn = true }
        // (a draft's own comes with it: a circle has no other name here)
        if (!c.optBoolean("draft")) str(c, "visibility").takeIf { it.isNotBlank() }?.let {
            composeVisibility = if (it == "private") "followers" else it
        }
        str(c, "lang").takeIf { it.isNotBlank() }?.let { composeLang = it }
        editId = str(c, "edit").ifBlank { null }
        quoteId = str(c, "quote").ifBlank { null }
        quoteOf = str(c, "quote_of")
        val media = c.optJSONArray("media")
        if (media != null) {
            attachments = (0 until media.length()).map { media.getJSONObject(it) }.map {
                Attachment("", "", str(it, "kind"), str(it, "alt"), str(it, "id"), str(it, "url"),
                    focus = it.optJSONArray("focus")?.let { f ->
                        f.optDouble(0).toFloat() to f.optDouble(1).toFloat() })
            }
        }
        editorOpened()
    }

    /** A reply whose parent isn't on screen (a redraft): only its id. */
    private var replyToId: String? = null

    /** A file the phone picked, copied into the cache and handed to the core:
     *  → (token, kind: image | video | audio), or null (said why). */
    private suspend fun handOver(uri: Uri): Pair<String, String>? {
        val app = getApplication<Application>()
        return try {
            val type = app.contentResolver.getType(uri) ?: ""
            val ext = MimeTypeMap.getSingleton().getExtensionFromMimeType(type) ?: "bin"
            val name = "upload-${System.nanoTime()}.$ext"
            val file = File(app.cacheDir, name)
            withContext(Dispatchers.IO) {
                val inp = app.contentResolver.openInputStream(uri) ?: error("unreadable")
                inp.use { i -> file.outputStream().use { i.copyTo(it) } }
            }
            val got = Core.upload(file.absolutePath, name)
            Core.failed(got)?.let { message = it; return null }
            got.optString("token") to when {
                type.startsWith("video/") -> "video"
                type.startsWith("audio/") -> "audio"
                else -> "image"
            }
        } catch (e: Exception) {
            message = e.message ?: e.toString()
            null
        }
    }

    /** Pictures or videos for the post being written. */
    fun attach(uris: List<Uri>) {
        val app = getApplication<Application>()
        val room = maxMedia() - attachments.size
        if (room <= 0) {
            message = app.getString(R.string.media_full, maxMedia())
            return
        }
        val turn = composeTurn
        uris.take(room).forEach { uri ->
            uploading += 1
            viewModelScope.launch {
                try {
                    val got = handOver(uri)
                    if (got != null && turn == composeTurn) {
                        val (token, kind) = got
                        attachments = attachments + Attachment(token, token, kind, preview = uri.toString())
                    }
                } finally {
                    uploading -= 1
                }
            }
        }
    }

    /** A place's file field (a new avatar, a header): the token for its form. */
    fun uploadFor(uri: Uri, done: (String) -> Unit) {
        viewModelScope.launch { handOver(uri)?.let { done(it.first) } }
    }

    /** ⋯ → reply with a quote: the post's words, each line after "> ". */
    fun quoteReply(p: PostItem) = leaveEditor { quoteInto(p) }

    private fun quoteInto(p: PostItem) {
        openEditor(p)
        val turn = composeTurn
        // post.quote_prefix, the leading @mentions left out — the windows' quote
        viewModelScope.launch {
            val got = Core.quoteLines(p.text.trim())
            if (turn != composeTurn) return@launch
            val quoted = if (Core.failed(got) == null) got.optString("text")
                         else p.text.trim().lines().joinToString("\n") { "> $it" } + "\n\n"
            composeCursor = -1
            composeText = composeText.trimEnd() + "\n" + quoted
        }
    }

    fun detach(a: Attachment) {
        attachments = attachments - a
    }

    /** Where a picture's previews centre on (tapped on it): -1…1, y up. */
    fun setFocus(a: Attachment, x: Float, y: Float) {
        attachments = attachments.map {
            if (it.token == a.token && it.id == a.id) it.copy(focus = x to y) else it
        }
    }

    /** A video's or sound's cover: a picture uploaded the same way, shown until it plays. */
    fun setCover(a: Attachment, uri: Uri) {
        uploadFor(uri) { token ->
            attachments = attachments.map {
                if (it.token == a.token && it.id == a.id) it.copy(cover = token,
                    coverPreview = uri.toString()) else it
            }
        }
    }

    // ---- "Edit the picture…" (common/imageedit: the screen collects the edit, the core
    // draws it — the windows' and the page's editor; a tester, 102)

    /** A still picture attached here, pictures can be edited (Pillow) and the button is on. */
    fun imageEditable(a: Attachment): Boolean {
        if (a.kind != "image" || a.token.isBlank()) return false
        // post.picture_edit_button off: no button by the picture
        if (editorFacts?.optJSONObject("image_edit")?.optBoolean("button", true) == false) return false
        val exts = editorFacts?.optJSONObject("image_edit")?.optJSONArray("exts") ?: return false
        val low = a.token.lowercase(Locale.ROOT)
        return (0 until exts.length()).any { low.endsWith(exts.optString(it)) }
    }

    /** The picture editor's words (img_*), as the core says them. */
    fun imageWord(key: String): String =
        editorFacts?.optJSONObject("image_edit")?.optJSONObject("words")?.optString(key)
            ?.ifBlank { null } ?: key

    /** The picture with the edit done as the core does it: PNG bytes, null — it failed. */
    suspend fun imagePreview(token: String, edit: JSONObject, side: Int = 1024): ByteArray? {
        val got = Core.imagePreview(token, edit, side)
        Core.failed(got)?.let { message = it; return null }
        return try {
            android.util.Base64.decode(got.optString("png"), android.util.Base64.DEFAULT)
        } catch (e: IllegalArgumentException) {
            null
        }
    }

    /** OK in the editor: the attachment is its edited copy (a new token, its picture);
     *  the focus point set anew — a crop moved what it pointed at. */
    fun applyImageEdit(a: Attachment, edit: JSONObject, done: () -> Unit) {
        viewModelScope.launch {
            val got = Core.imageApply(a.token, edit)
            Core.failed(got)?.let { message = it; done(); return@launch }
            val token = got.optString("token")
            if (token.isNotBlank() && token != a.token) {
                val app = getApplication<Application>()
                val file = File(app.cacheDir, "edited-${token.substringBefore('.')}.png")
                val ok = withContext(Dispatchers.IO) {
                    try {
                        file.writeBytes(android.util.Base64.decode(got.optString("png"),
                            android.util.Base64.DEFAULT))
                        true
                    } catch (e: Exception) {
                        false
                    }
                }
                attachments = attachments.map {
                    if (it.token == a.token && it.id == a.id) it.copy(token = token, name = token,
                        preview = if (ok) Uri.fromFile(file).toString() else it.preview,
                        focus = null) else it
                }
            }
            done()
        }
    }

    fun describe(a: Attachment, alt: String) {
        attachments = attachments.map { if (it.token == a.token && it.id == a.id) it.copy(alt = alt) else it }
    }

    // ---- JSON → items ------------------------------------------------------------------
    private fun jsonText(x: Any?): String = when (x) {
        null, JSONObject.NULL -> "null"
        is String -> JSONObject.quote(x)
        else -> x.toString()
    }

    private fun parseLanes(arr: JSONArray) = (0 until arr.length()).map {
        val o = arr.getJSONObject(it)
        LaneItem(o.optString("name"), o.optString("title"), o.optInt("unread"),
            if (o.isNull("group")) null else o.optString("group"))
    }

    private fun parseButton(o: JSONObject?): PlaceButton? = o?.let { b ->
        val act = b.optJSONArray("act") ?: JSONArray()
        PlaceButton(b.optString("label"), List(act.length()) { act.optString(it) },
            b.optBoolean("primary"), b.optString("tip"))
    }


    private fun parseAccount(o: JSONObject?) = AccountItem(str(o, "id"), str(o, "handle"),
        str(o, "name").ifBlank { str(o, "handle") }, str(o, "avatar"))

    private fun parsePageView(o: JSONObject): PageView {
        val rows = o.optJSONArray("rows") ?: JSONArray()
        val form = o.optJSONArray("form") ?: JSONArray()
        val tabs = o.optJSONArray("tabs") ?: JSONArray()
        return PageView(
            name = str(o, "name"), title = str(o, "title"), arg = str(o, "arg"), hint = str(o, "hint"),
            tabs = (0 until tabs.length()).map { tabs.getJSONArray(it) }
                .map { it.optString(0) to it.optString(1) },
            tab = str(o, "tab"),
            rows = (0 until rows.length()).map { rows.getJSONObject(it) }.map { r ->
                val bs = r.optJSONArray("buttons") ?: JSONArray()
                PageRow(str(r, "kind"), str(r, "title"), str(r, "line"), str(r, "key"),
                    (0 until bs.length()).mapNotNull { parseButton(bs.optJSONObject(it)) },
                    r.optJSONObject("post")?.let { parsePost(it) },
                    r.optJSONObject("account")?.let { parseAccount(it) }, str(r, "html"),
                    r.optJSONArray("qr")?.let { q -> (0 until q.length()).map { q.optString(it) } }
                        ?: emptyList())
            },
            form = (0 until form.length()).map { form.getJSONObject(it) }.map { f ->
                val ch = f.optJSONArray("choices") ?: JSONArray()
                PageField(str(f, "name"), str(f, "label"), f.optString("kind", "line"),
                    if (f.isNull("value")) null else f.opt("value"),
                    (0 until ch.length()).map { ch.getJSONArray(it) }
                        .map { it.optString(0) to it.optString(1) }, str(f, "tip"),
                    f.optBoolean("scan", false), f.optBoolean("folder", false))
            },
            submit = parseButton(o.optJSONObject("submit")), more = parseButton(o.optJSONObject("more")),
            empty = str(o, "empty"))
    }

    private fun parseProfile(o: JSONObject): ProfileView {
        val acc = o.optJSONObject("account") ?: JSONObject()
        val fields = acc.optJSONArray("fields") ?: JSONArray()
        val meta = o.optJSONArray("meta") ?: JSONArray()
        val acts = o.optJSONArray("actions") ?: JSONArray()
        val shows = o.optJSONArray("shows") ?: JSONArray()
        return ProfileView(
            account = parseAccount(acc), note = str(acc, "note"), header = str(acc, "header"),
            counts = str(acc, "counts"),
            fields = (0 until fields.length()).map { fields.getJSONObject(it) }
                .map { Triple(str(it, "name"), str(it, "value"), it.optBoolean("verified")) },
            own = acc.optBoolean("own"),
            meta = (0 until meta.length()).map { meta.optString(it) },
            noteLine = str(o, "note_line"),
            actions = (0 until acts.length()).map { acts.getJSONObject(it) }
                .map { ProfileButton(str(it, "key"), str(it, "label"), str(it, "tip"), it.optBoolean("primary")) },
            shows = (0 until shows.length()).map { shows.getJSONObject(it) }
                .map { Triple(str(it, "key"), str(it, "label"), it.optBoolean("on")) },
            showTip = str(o, "show_tip"),
            posts = parsePosts(o.optJSONArray("posts")),
            pinned = (o.optJSONArray("posts") ?: JSONArray()).let { a ->
                (0 until a.length()).map { a.getJSONObject(it) }.filter { it.optBoolean("pinned") }
                    .map { it.optString("item", it.optString("id")) }.toSet()
            },
            featured = (o.optJSONArray("featured") ?: JSONArray()).let { a ->
                (0 until a.length()).map { a.getJSONObject(it) }.map { f ->
                    val tags = f.optJSONArray("tags") ?: JSONArray()
                    val people = f.optJSONArray("people") ?: JSONArray()
                    FeaturedLine(str(f, "title"), str(f, "text"),
                        (0 until tags.length()).map { tags.optString(it) },
                        (0 until people.length()).map { parseAccount(people.getJSONObject(it)) })
                }
            },
            familiar = str(o, "familiar"),
            moved = o.optJSONObject("moved")?.let { m ->
                str(m, "text") to parseAccount(m.optJSONObject("account")) },
            movedOpen = o.optJSONObject("moved")?.let { str(it, "open") } ?: "",
            older = parseOlder(o.optJSONObject("older")),
            maxId = str(o, "max_id"))
    }

    private fun parseOlder(o: JSONObject?) = o?.let { OlderOffer(str(it, "label"), str(it, "cursor")) }

    /** "More" under a profile: the next posts, mine first, then from their own server. */
    fun profileMore(p: Place.Profile) {
        val v = profiles[p] ?: return
        val offer = v.older ?: return
        if (v.loadingMore) return
        profiles[p] = v.copy(loadingMore = true)
        viewModelScope.launch {
            val got = Core.accountMore(p.id, p.show, v.maxId, offer.cursor)
            val now = profiles[p] ?: return@launch
            if (Core.failed(got) != null) {
                message = Core.failed(got)
                profiles[p] = now.copy(loadingMore = false)
                return@launch
            }
            val have = now.posts.map { it.key }.toSet()
            profiles[p] = now.copy(
                posts = now.posts + parsePosts(got.optJSONArray("posts")).filter { it.key !in have },
                maxId = str(got, "max_id").ifBlank { now.maxId },
                older = parseOlder(got.optJSONObject("older")), loadingMore = false)
            // from their own server: how many came ("12 posts from host · old posts…")
            str(got, "said").takeIf { it.isNotBlank() }?.let { message = it }
        }
    }

    private fun parsePosts(arr: JSONArray?): List<PostItem> =
        if (arr == null) emptyList() else (0 until arr.length()).map { parsePost(arr.getJSONObject(it)) }

    private fun str(o: JSONObject?, key: String): String =
        if (o == null || o.isNull(key)) "" else o.optString(key)

    /** The lane's rows in the server's order (oldest first): its posts and, among them, the
     *  events it takes (web lane "events": {key, event, before}) — each before the post it
     *  came before, the rest after the last; a lane of events only has nothing else. */
    private fun withEvents(list: List<PostItem>, events: JSONArray?): List<PostItem> {
        if (events == null || events.length() == 0) return list
        val before = HashMap<String, MutableList<PostItem>>()
        val after = mutableListOf<PostItem>()
        for (i in 0 until events.length()) {
            val e = events.optJSONObject(i) ?: continue
            val row = parseEvent(e) ?: continue
            val at = str(e, "before")
            if (at.isBlank()) after += row else before.getOrPut(at) { mutableListOf() } += row
        }
        return list.flatMap { p -> (before[p.id] ?: emptyList()) + p } + after
    }

    private fun pairs(arr: JSONArray?): List<Pair<String, String>> =
        if (arr == null) emptyList() else (0 until arr.length()).mapNotNull { arr.optJSONArray(it) }
            .map { it.optString(0) to it.optString(1) }

    /** An event's row ({key, event: EventParts}) as a row of the lane: a PostItem whose
     *  `event` is set, its key "event:<id>" (what Core.read marks seen). */
    private fun parseEvent(e: JSONObject): PostItem? {
        val key = str(e, "key").takeIf { it.isNotBlank() } ?: return null
        val x = e.optJSONObject("event") ?: return null
        val ev = EventItem(kind = str(x, "kind"), people = pairs(x.optJSONArray("people")),
            peopleHtml = x.optJSONArray("people_html")?.let { a ->
                (0 until a.length()).map { a.optString(it) } } ?: emptyList(),
            more = str(x, "more"), what = str(x, "what"), whenText = str(x, "when"),
            notice = str(x, "notice"), post = str(x, "post"), postLink = str(x, "post_link"),
            hide = str(x, "hide"), hideTip = str(x, "hide_tip"),
            answers = pairs(x.optJSONArray("answers")),
            answerWords = pairs(x.optJSONArray("answer_words")), tip = str(x, "tip"))
        return PostItem(key = key, id = key, sid = key, alias = "", name = "", handle = "",
            avatar = "", created = "", text = "", warning = "", sensitive = false,
            media = emptyList(), card = null, poll = "", html = "", url = "", shared = false,
            bookmarked = false, unread = x.optBoolean("unread"), sharedBy = "",
            contextHandle = "", contextText = "", replies = 0, shares = 0, likes = 0,
            liked = false, number = null, depth = 0, event = ev)
    }

    /** A line around a card ({text, link}) as (words, link); null — none. */
    private fun bit(o: JSONObject?): Pair<String, String>? =
        str(o, "text").takeIf { it.isNotBlank() }?.let { it to str(o, "link") }

    private fun parsePost(o: JSONObject): PostItem {
        val acc = o.optJSONObject("account") ?: JSONObject()
        val ctx = o.optJSONObject("context")
        val counts = o.optJSONObject("counts") ?: JSONObject()
        val mine = o.optJSONObject("mine") ?: JSONObject()
        val by = o.optJSONObject("shared_by")
        val media = o.optJSONArray("media") ?: JSONArray()
        val card = o.optJSONObject("card")
        val poll = o.optJSONObject("poll")
        return PostItem(
            key = o.optString("item", o.optString("id")), id = o.optString("id"),
            sid = o.optString("sid", o.optString("id")),
            openAt = o.optString("open_at").ifBlank { "post" },
            alias = str(o, "alias"),
            name = str(acc, "name").ifBlank { str(acc, "handle") },
            handle = str(acc, "handle"), avatar = str(acc, "avatar"),
            created = str(o, "created"),
            text = str(o, "text").trim(), warning = str(o, "warning"),
            sensitive = o.optBoolean("sensitive"),
            media = (0 until media.length()).map {
                val m = media.getJSONObject(it)
                MediaItem(str(m, "kind"), str(m, "preview"), str(m, "url"), str(m, "alt"),
                    m.optInt("w"), m.optInt("h"), str(m.optJSONObject("file"), "name"),
                    m.optJSONObject("file")?.optBoolean("text") ?: false, it,
                    str(m, "elsewhere"),
                    (m.optJSONArray("focus")?.optDouble(0) ?: 0.0).toFloat(),
                    (m.optJSONArray("focus")?.optDouble(1) ?: 0.0).toFloat(),
                    str(m, "far"))
            }.filter { it.preview.isNotBlank() || it.url.isNotBlank() },
            card = card?.let { LinkCard(str(it, "url"), str(it, "title"), str(it, "provider"),
                str(it, "image"), str(it, "description")) },
            poll = poll?.let { p ->
                val opts = p.optJSONArray("options") ?: JSONArray()
                ((0 until opts.length()).map {
                    val x = opts.getJSONObject(it)
                    "${str(x, "title")} — ${x.optInt("share")}%"
                } + str(p, "summary")).filter { it.isNotBlank() }.joinToString("\n")
            } ?: "",
            html = str(o, "html"), url = str(o, "url"),
            shared = mine.optBoolean("shared"), bookmarked = mine.optBoolean("bookmarked"),
            unread = o.optBoolean("unread"),
            fresh = o.optBoolean("fresh"),
            answersId = o.optJSONObject("answers")?.optString("id") ?: "",
            answersWords = o.optJSONObject("answers")?.optString("words") ?: "",
            answersNumber = o.optJSONObject("answers")?.optInt("n") ?: 0,
            numberAlias = o.optBoolean("number_alias"),  // in a thread: come since it was last open
            sharedBy = by?.let { str(it, "name").ifBlank { str(it, "handle") } } ?: "",
            contextHandle = str(ctx, "handle"),
            contextText = str(ctx, "text"),
            // the whole thread's comments when known (common/actions.thread_count)
            replies = counts.optInt("thread", counts.optInt("replies")), shares = counts.optInt("shares"),
            likes = counts.optInt("likes"), liked = mine.optBoolean("liked"),
            dislikes = o.optInt("dislikes"), disliked = o.optBoolean("disliked"),
            title = o.optJSONObject("words")?.let { str(it, "title") } ?: str(o, "title"),
            number = if (o.has("number") && !o.isNull("number")) o.optInt("number") else null,
            depth = o.optInt("depth"),
            branch = o.optJSONArray("branch")?.let { a -> (0 until a.length()).map { a.optString(it) } }
                ?: emptyList(),
            indent = o.optInt("indent"),
            accountId = str(acc, "id"),
            pollOptions = poll?.optJSONArray("options")?.let { a ->
                (0 until a.length()).map { str(a.getJSONObject(it), "title") } } ?: emptyList(),
            pollMultiple = poll?.optBoolean("multiple") ?: false,
            pollShares = poll?.optJSONArray("options")?.let { a ->
                (0 until a.length()).map { a.getJSONObject(it).optInt("share") } } ?: emptyList(),
            pollMine = poll?.optJSONArray("mine")?.let { a ->
                (0 until a.length()).map { a.optInt(it) }.toSet() } ?: emptySet(),
            pollSummary = poll?.let { str(it, "summary") } ?: "",
            pollOpen = poll != null && !poll.optBoolean("voted") && !poll.optBoolean("expired") &&
                !o.optBoolean("own"),
            own = o.optBoolean("own"),
            edited = o.optBoolean("edited"),
            visibility = str(o, "visibility"),
            lanePrivate = o.optBoolean("lane_private", false),
            canBoost = o.optBoolean("can_boost", true),
            buttons = o.optJSONArray("buttons")?.let { a -> List(a.length()) { a.optString(it) } }
                ?: listOf("reply", "like", "boost", "bookmark"),
            chars = str(o, "chars"),
            blocks = o.optJSONArray("blocks")?.let { a ->
                (0 until a.length()).mapNotNull { a.optJSONObject(it) }.map { b ->
                    PostBlock(str(b, "kind"), str(b, "html"), b.optInt("index", -1), str(b, "src"),
                        str(b, "alt"), str(b, "link"))
                }.filter { it.kind == "text" && it.html.isNotBlank() ||
                           it.kind == "image" && (it.index >= 0 || it.src.isNotBlank()) }
            } ?: emptyList(),
            foldHtml = str(o.optJSONObject("fold"), "html"),
            foldLabel = str(o.optJSONObject("fold"), "label"),
            nameHtml = str(acc, "name_html"),
            nameColor = str(acc, "color"),
            labels = o.optJSONObject("words")?.optJSONArray("meta")?.let { m ->
                (0 until m.length()).mapNotNull { m.optJSONObject(it)?.optString("text") }
                    .filter { it.isNotBlank() }.joinToString(" · ") } ?: "",
            reactions = o.optJSONObject("words")?.optString("reactions") ?: "",
            meta = o.optJSONObject("words")?.optJSONArray("meta")?.let { a ->
                // the time stands in the head already
                (0 until a.length()).mapNotNull { a.optJSONObject(it) }
                    .filter { str(it, "kind") != "time" }.mapNotNull { bit(it) } } ?: emptyList(),
            foldedBy = o.optJSONObject("words")?.takeIf { it.optBoolean("folded") }?.let { w ->
                str(w, "warning").split(" · ").firstOrNull().orEmpty() } ?: "",
            quoteLine = bit(o.optJSONObject("words")?.optJSONObject("quote")),
            quoteInner = bit(o.optJSONObject("words")?.optJSONObject("quote_inner")),
            quoteOff = o.optJSONObject("words")?.let { it.isNull("quote") } ?: false,
            conversation = bit(o.optJSONObject("words")?.optJSONObject("conversation")),
            boosted = bit(o.optJSONObject("words")?.optJSONObject("boosted")),
            boostedHtml = o.optJSONObject("words")?.let { str(it, "boosted_html") } ?: "",
            contextLine = bit(o.optJSONObject("words")?.optJSONObject("context")),
            newcomer = bit(o.optJSONObject("words")?.optJSONObject("newcomer")),
            threadNews = bit(o.optJSONObject("words")?.optJSONObject("thread_news")),
            myReplies = o.optJSONObject("words")?.optJSONArray("my_replies")?.let { a ->
                (0 until a.length()).mapNotNull { bit(a.optJSONObject(it)) } } ?: emptyList(),
            via = o.optJSONObject("via")?.optString("text") ?: "",
            viaColor = o.optJSONObject("via")?.optString("color") ?: "",
            quoteId = str(o.optJSONObject("quote"), "id"),
            quoteWho = o.optJSONObject("quote")?.optJSONObject("account")?.let { a ->
                str(a, "name").ifBlank { str(a, "handle") } } ?: "",
            quoteWhoHtml = o.optJSONObject("quote")?.optJSONObject("account")?.let { a ->
                str(a, "name_html") } ?: "",
            quoteText = o.optJSONObject("quote")?.let { q ->
                str(q, "text").ifBlank { str(q, "note") } } ?: "",
        )
    }
}
