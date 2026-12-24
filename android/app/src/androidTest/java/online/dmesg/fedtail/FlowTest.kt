package online.dmesg.fedtail

import android.content.Context
import android.content.Intent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.ComposeTimeoutException
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.isOff
import androidx.compose.ui.test.isOn
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.click
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertWidthIsAtLeast
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.unit.dp
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeDown
import androidx.compose.ui.test.swipeUp
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.lifecycle.ViewModelProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.After
import org.junit.Before
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * The app's ways on the emulator, in the demo world (tools/showcase.py: Мира, Кот, the
 * router thread): tap and check what came of it — where CI's screenshots only look.
 * The emulator speaks English; the made-up posts are Russian.
 */
@RunWith(AndroidJUnit4::class)
class FlowTest {
    @get:Rule
    val compose = createEmptyComposeRule()

    private var scenario: ActivityScenario<MainActivity>? = null

    private fun launch(vararg extras: Pair<String, Any>) {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val intent = Intent(context, MainActivity::class.java).putExtra("demo", true)
        extras.forEach { (k, v) ->
            when (v) {
                is String -> intent.putExtra(k, v)
                is Boolean -> intent.putExtra(k, v)
            }
        }
        scenario = ActivityScenario.launch(intent)
    }

    /** No background round left scheduled from an earlier run on this device: the system
     *  woke it with the test's process, and its core — made without the demo, for the
     *  main profile — came before the screen's and asked example.test itself (13.12, an
     *  API 30 emulator used before: every run). */
    @Before
    fun noRounds() {
        androidx.work.WorkManager.getInstance(ApplicationProvider.getApplicationContext())
            .cancelAllWork().result.get()
    }

    @After
    fun close() {
        scenario?.close()
        if (TextSelection.active) TextSelection.clear()  // never into the next test
    }

    /** Python starts slowly on an emulator: the first screen gets a minute and a half. */
    private fun waitText(text: String, ms: Long = 90_000) = waitFor("text \"$text\"", ms) {
        compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty()
    }

    /** Text in the open list wherever it stands, scrolled to as a hand would: a lazy list
     *  composes only the cards on screen, and one come in below them isn't in the tree
     *  at all (an answer to the thread's post: "− 3" counted it, the screen ended at /3
     *  over the reply bar — CI, 30.11 and 01.12). */
    private fun waitTextInList(text: String, ms: Long) {
        val wanted = hasText(text, substring = true)
        val until = System.currentTimeMillis() + ms
        while (System.currentTimeMillis() < until) {
            if (compose.onAllNodes(wanted).fetchSemanticsNodes().isNotEmpty()) return
            val lists = compose.onAllNodes(hasScrollToNodeAction())
            for (i in lists.fetchSemanticsNodes().indices) {
                try {
                    lists[i].performScrollToNode(wanted)
                    waitText(text, 5_000)
                    return
                } catch (e: AssertionError) {  // not (yet) in this list
                } catch (e: IllegalStateException) {
                }
            }
            Thread.sleep(500)
        }
        waitText(text, 1)  // says what the screen held
    }

    /** What the first fold button says ("− 4", "+ 4"): the count is the core's, the
     *  demo's thread grows (0.26.0: four answers under /1, the test still waited "+ 2"). */
    private fun foldLabel(): String = steady {
        compose.onAllNodesWithContentDescription("Fold or unfold this comment's branch",
            useUnmergedTree = true).fetchSemanticsNodes().firstOrNull()
            ?.config?.getOrNull(SemanticsProperties.Text)?.joinToString("") ?: ""
    }

    /** The first fold button pressed: the branch away (folded) or back. It toggles, so it
     *  is pressed again only after the wait, and only while the state is still the old. */
    private fun fold(folded: Boolean) {
        // the press lost on a loaded emulator now and then (CI, 13.12: the screen held the
        // button, the branch unfolded, 10 s on): pressed again only when the state, looked
        // at after the wait, is still the old one — a slow press landing late isn't undone
        val reached = { compose.onAllNodesWithText("/2").fetchSemanticsNodes().isEmpty() == folded }
        for (attempt in 1..3) {
            if (steady { reached() }) return
            steady { compose.onAllNodesWithContentDescription("Fold or unfold this comment's branch")
                .onFirst().performClick() }
            try {
                compose.waitUntil(10_000) { steady { reached() } }
                return
            } catch (e: ComposeTimeoutException) {
                if (attempt == 3) waitFor(if (folded) "the branch folded away" else "the branch back", 1) { reached() }
            }
        }
    }

    /** A card's sheet opened by `press` (its ⋯, its long press): pressed again while the
     *  sheet isn't there — a press on a card being drawn anew was lost now and then on CI's
     *  emulator (the screen held the card, no sheet: 11.11, 30–31.10). The sheet's
     *  "Profile of @" stands at once; the core's items come after. */
    private fun openSheet(press: () -> Unit) {
        val open = { compose.onAllNodesWithText("Profile of @", substring = true)
            .fetchSemanticsNodes().isNotEmpty() }
        for (attempt in 1..3) {
            press()
            compose.waitForIdle()
            try {
                compose.waitUntil(15_000) { open() }
                return
            } catch (e: ComposeTimeoutException) {
                if (attempt == 3) waitFor("the card's sheet", 1) { open() }
            }
        }
    }

    /** An item of the lane's ⋮ (09.11: refresh, find, mark all read live there). */
    private fun laneMenu(item: String) {
        compose.onAllNodesWithContentDescription("More: find", substring = true).onFirst()
            .performClick()
        waitText(item)
        compose.onAllNodesWithText(item).onFirst().performClick()
    }

    private fun waitDescription(text: String, ms: Long = 30_000, substring: Boolean = false) =
        waitFor("description \"$text\"", ms) {
            compose.onAllNodesWithContentDescription(text, substring = substring)
                .fetchSemanticsNodes().isNotEmpty()
        }

    /** A look at the semantics tree from the test's thread, tried again when Compose says
     *  it was read while the main thread was laying out ("Detected multithreaded access
     *  to SnapshotStateObserver" — a loaded emulator, 14.12: three different tests, now and
     *  then, never twice the same one). Only that error is waited out. */
    private fun <T> steady(block: () -> T): T {
        var last: IllegalArgumentException? = null
        repeat(20) {
            try {
                return block()
            } catch (e: IllegalArgumentException) {
                if (e.message?.contains("multithreaded") != true) throw e
                last = e
                compose.waitForIdle()
                Thread.sleep(250)
            }
        }
        throw last!!
    }

    /** Waits; on a timeout says what it waited for and what the screen held instead. */
    private fun waitFor(what: String, ms: Long, ok: () -> Boolean) {
        try {
            compose.waitUntil(ms) { steady { ok() } }
        } catch (e: ComposeTimeoutException) {
            val screen = try {
                // unmerged: a card's words merged into its node said only "К" (21.11)
                compose.onAllNodes(isRoot(), useUnmergedTree = true).fetchSemanticsNodes()
                    .joinToString("\n---\n") { it.printTree() }
            } catch (x: Throwable) {
                "(no screen: $x)"
            }
            throw AssertionError("waited ${ms / 1000} s for $what; the screen:\n$screen", e)
        }
    }

    private fun SemanticsNode.printTree(depth: Int = 0): String {
        val words = (config.getOrNull(SemanticsProperties.Text)?.joinToString(" ") ?: "") +
            (config.getOrNull(SemanticsProperties.ContentDescription)
                ?.joinToString(" ", prefix = " [", postfix = "]") ?: "")
        val me = if (words.isBlank()) "" else "  ".repeat(depth) + words.trim() + "\n"
        return me + children.joinToString("") { it.printTree(depth + 1) }
    }

    /** A post's card: clickable, with an author's @handle in its words. */
    private val card = hasClickAction() and hasText("@", substring = true)

    private fun back() = scenario!!.onActivity { it.onBackPressedDispatcher.onBackPressed() }

    /** The overview of lanes is up: its title. ("Read in a row" was its mark until the
     *  button went, 112da6a8 — five tests waited 90 s for it in vain since.) */
    private fun overview() = waitText("Lanes", 90_000)

    @Test
    fun theOverviewOpensALaneAndAThread() {
        launch()
        overview()
        compose.onAllNodesWithText("Home").onFirst().performClick()
        waitDescription("open now", substring = true)                 // a lane's title bar
        // a card — whichever stands first: the screenshots before have read some already,
        // and a lane opens on its first unread post
        waitFor("a card", 90_000) {
            compose.onAllNodes(card).fetchSemanticsNodes().isNotEmpty()
        }
        // one standing whole on screen: the first may sit half under the title bar, and a
        // tap at its middle would land on the bar
        val nodes = compose.onAllNodes(card).fetchSemanticsNodes()
        val bottom = compose.onAllNodes(isRoot()).fetchSemanticsNodes().maxOf { it.boundsInRoot.bottom }
        val whole = nodes.indices.firstOrNull { i ->
            nodes[i].boundsInRoot.top > 250f && nodes[i].boundsInRoot.bottom < bottom
        } ?: nodes.indices.maxBy { nodes[it].boundsInRoot.top }
        // the card's own action, not a tap at its middle: that lands on a picture when
        // the first unread has one, and opens the viewer, not the thread
        compose.onAllNodes(card)[whole].performSemanticsAction(SemanticsActions.OnClick)
        // the thread, numbered as a tree: its first post is /0 — whichever card it was
        // (a second run on the same device opens the lane elsewhere, at a post nobody
        // answered: "/1" was waited for in vain, 24.11)
        waitText("/0")
        waitText("Thread")
        back()
        waitDescription("open now", substring = true)                 // back in the lane…
        back()
        overview()                                      // …and back on the overview
    }

    @Test
    fun aSelectionLetsGoOnATapAndOnBack() {
        // 12.11: a post's words selected — a tap beside them opened the post, Back went
        // back in the lane, and nothing let go of them
        launch("thread" to "101")
        waitText("/1")
        fun thread() = compose.onAllNodesWithText("/1", substring = true)
            .fetchSemanticsNodes().isNotEmpty()
        fun select() {
            // the words of post 101 (tools/showcase.py): a post's own text, selectable;
            // pressed again when the press was lost (CI's emulator, now and then: 12.11;
            // five times since 08.12)
            for (attempt in 1..5) {
                // each try a little different (the place, how long): a press that did
                // not take on a loaded emulator (CI, 08.12 on) is not the same press again
                compose.onAllNodesWithText("протри контакты", substring = true).onFirst()
                    .performTouchInput {
                        longClick(Offset(width * (0.3f + 0.1f * attempt), centerY),
                            durationMillis = 400L + 300L * attempt)
                    }
                compose.waitForIdle()
                try {
                    compose.waitUntil(8_000) { TextSelection.active }
                    break
                } catch (e: ComposeTimeoutException) {
                    if (attempt == 5) waitFor("a selection", 1) { TextSelection.active }
                }
            }
            compose.waitForIdle()  // the cards drawn anew: their Back on (a hand is slower)
        }
        select()
        compose.onAllNodes(isRoot()).onFirst().performTouchInput { click(centerLeft) }
        waitFor("the selection gone", 5_000) { !TextSelection.active }
        waitFor("the thread still there after the tap", 15_000) { thread() }
        select()
        back()
        compose.waitForIdle()
        assertFalse(TextSelection.active)
        waitFor("the thread still there after Back", 15_000) { thread() }
        back()                                          // the next Back goes back as ever
        waitFor("the thread left", 15_000) {
            compose.onAllNodesWithText("/1", substring = true).fetchSemanticsNodes().isEmpty()
        }
    }

    @Test
    fun anAnswerFromElsewhereGrowsTheOpenThread() {
        // the open thread takes someone's answer in by itself, a round bringing it (the
        // bridge's "threads" count → AppModel.watch): tests/scenario.py's watch_thread
        launch("thread" to "101")
        waitText("/1")
        val words = "an answer from elsewhere " + System.currentTimeMillis()
        kotlinx.coroutines.runBlocking { Core.demoHappen("answer", "101", words) }
        // it comes in under 101's branch, below what the screen holds: scrolled to
        waitTextInList(words, 40_000)
    }

    @Test
    fun aMentionReachesTheShade() {
        // Android 11 and 12 have no notification permission to grant: the app's check said
        // "denied" there and no note ever came (24.11). 13 and later: granted here, as
        // the reader's "Allow" does.
        val context = ApplicationProvider.getApplicationContext<Context>()
        if (android.os.Build.VERSION.SDK_INT >= 33)
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().uiAutomation
                .grantRuntimePermission(context.packageName,
                                        "android.permission.POST_NOTIFICATIONS")
        val nm = context.getSystemService(android.app.NotificationManager::class.java)
        nm.cancelAll()
        launch()
        overview()
        val words = "a word for the shade " + System.currentTimeMillis()
        fun shown() = nm.activeNotifications.any {
            (it.notification.extras.getCharSequence("android.text") ?: "").contains(words)
        }
        // (the first look at the notes after a start only remembers where they end: asked
        // again until one is in the shade)
        var asked = 0L
        waitFor("the mention in the shade", 90_000) {
            if (!shown() && System.currentTimeMillis() - asked > 8_000) {
                asked = System.currentTimeMillis()
                kotlinx.coroutines.runBlocking { Core.demoHappen("mention", "101", words) }
            }
            shown()
        }
    }

    @Test
    fun theEditorStaysWhenThePhoneIsTurned() {
        // from the overview no lane is open; on its side the phone shows one beside the
        // overview — bringing it in closed the editor, and what was typed went out of
        // sight (24.11: a draft kept it, but nothing said so)
        launch()
        overview()
        compose.onAllNodesWithContentDescription("Write").onFirst().performClick()
        waitDescription("Send")
        val words = "turned " + System.currentTimeMillis()
        compose.onAllNodes(hasSetTextAction()).onFirst().performTextInput(words)
        waitText(words)
        scenario!!.onActivity {
            it.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
        }
        waitText(words, 30_000)
        waitDescription("Send")
        scenario!!.onActivity {
            it.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        }
        waitText(words, 30_000)
        compose.onAllNodesWithContentDescription("Discard").onFirst().performClick()
    }

    @Test
    fun theOverviewIsStillThereAfterATurn() {
        // on its side the phone shows a lane beside the overview; upright again, that
        // lane stayed — the reader was on the overview and found themselves in a lane
        // nobody opened (24.11)
        launch()
        overview()
        fun inALane() = compose.onAllNodesWithContentDescription("open now", substring = true)
            .fetchSemanticsNodes().isNotEmpty()
        scenario!!.onActivity {
            it.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
        }
        waitFor("the lane beside the overview", 30_000) { inALane() }
        scenario!!.onActivity {
            it.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
        }
        waitFor("the overview alone again", 30_000) { !inALane() }
        overview()
    }

    @Test
    fun anErrorInPlaceOfAListIsNoCrash() {
        // the core made anew under a screen asking for the lanes: the app closed (23.12)
        assertTrue(Core.listOrNull("{\"error\": \"ProgrammingError: closed\"}") == null)
        assertTrue(Core.listOrNull(" [1, 2]")?.length() == 2)
    }

    private fun post(key: String, likes: Int = 0) = PostItem(key = key, id = key, sid = key,
        alias = "", name = "", handle = "", avatar = "", created = "", text = "t",
        warning = "", sensitive = false, media = emptyList(), card = null, poll = "",
        html = "", url = "", shared = false, bookmarked = false, unread = false,
        sharedBy = "", contextHandle = "", contextText = "", replies = 0, shares = 0,
        likes = likes, liked = false, number = null, depth = 0)

    @Test
    fun whatIsDoneWhileALaneIsOnItsWayStays() {
        // a like tapped while a round's list was being made: the older list took it back
        val had = listOf(post("1").copy(unread = true), post("2").copy(unread = true), post("3"))
        val shown = listOf(had[0].copy(liked = true, likes = 1), had[1].copy(unread = false), had[2])
        val came = listOf(had[0].copy(replies = 2), had[1].copy(replies = 3),
                          post("3", likes = 7), post("4"))
        val now = withMeanwhile(had, shown, came)
        assertTrue(now[0].liked && now[0].likes == 1 && now[0].unread && now[0].replies == 2)
        assertTrue(!now[1].unread && now[1].replies == 3)
        assertTrue(now[2] === came[2] && now[3] === came[3])  // not touched: as they came
        assertTrue(withMeanwhile(had, had, came) === came)
    }

    @Test
    fun refreshesOnTheirWayTogetherShowTheNewest() {
        // what one refresh brought was taken for the reader's doing, and kept over the next's
        val loads = LaneLoads()
        val asked = listOf(post("1", likes = 3), post("2"))
        val a = loads.begin(asked)
        val b = loads.begin(asked)
        val lost = loads.begin(asked)
        loads.end()  // that one failed
        var screen = loads.take(a, true, asked, listOf(post("1", likes = 5), post("2")))!!
        loads.end()
        assertTrue(screen[0].likes == 5)
        screen = listOf(screen[0], screen[1].copy(liked = true, likes = 1))  // a tap
        screen = loads.take(b, true, screen, listOf(post("1", likes = 7), post("2")))!!
        assertTrue(screen[0].likes == 7 && screen[1].liked)
        assertTrue(loads.take(a, true, screen, asked) == null)  // older than the screen
        assertTrue(loads.take(a, false, screen, asked) === asked)  // an opening: always
        loads.end()
        // all over: the next is measured against the screen as it is, the failed one or not
        val c = loads.begin(screen)
        assertTrue(c > lost)
        val now = loads.take(c, true, screen, listOf(post("1", likes = 8), post("2")))!!
        assertTrue(now[0].likes == 8 && !now[1].liked)  // unliked elsewhere since
    }

    @Test
    fun aRoundKeepsThePostsThatDidNotChange() {
        // a card is drawn again when its post is another object: every round made them all
        val had = listOf(post("1"), post("2"))
        val now = sameAsBefore(had, listOf(post("2", likes = 1), post("1"), post("3")))
        assertTrue(now.map { it.key } == listOf("2", "1", "3"))
        assertTrue(now[1] === had[0])
        assertTrue(now[0].likes == 1)
    }

    @Test
    fun aThreadStandsOnThePostItWasOpenedAt() {
        // the head's place in the list was counted before the list had it: every other
        // opening stood one post too far, the comment tapped under the bar (23.12 — the
        // fold tests pressed its button there and nothing came of it). A race: five times
        repeat(5) { n ->
            launch("thread" to "101")
            waitText("/2")
            compose.waitForIdle()
            val top = steady { compose.onAllNodesWithText("/1").fetchSemanticsNodes()
                .firstOrNull()?.boundsInRoot }
            // (what is scrolled away is clipped to nothing)
            assertTrue("opening ${n + 1}: the comment opened is off the screen ($top)",
                top != null && top.height > 0f)
            scenario?.close()
        }
    }

    @Test
    fun aThreadsBranchFoldsAndUnfolds() {
        // the windows' and the terminal's "-", the page's "− N": a top comment's branch
        // away on a tap and back on the next (the phone had no such thing, 24.11)
        launch("thread" to "101")
        waitText("/1")
        waitText("/2")
        waitDescription("Fold or unfold this comment's branch")
        val count = foldLabel().removePrefix("− ")
        assertTrue("the branch's size on its button: ${foldLabel()}", count.toIntOrNull() != null)
        fold(true)
        waitText("+ $count")
        fold(false)
        waitText("− $count")
    }

    @Test
    fun aFoldedBranchIsRememberedWhenAsked() {
        // threads.remember_folded (off by default): the branch folded is folded when the
        // thread is opened again — the core keeps it, the same for the windows
        val foldButton = "Fold or unfold this comment's branch"
        fun second() = compose.onAllNodesWithText("/2").fetchSemanticsNodes()
        fun kept() = kotlinx.coroutines.runBlocking { Core.thread("101") }
            .optJSONArray("folded")?.length() ?: 0
        launch()
        overview()
        // (into the config file, as the settings page does: the next launch makes the
        // core anew with it)
        kotlinx.coroutines.runBlocking { Core.settingSet("threads", "remember_folded", "true") }
        try {
            scenario?.close()
            launch("thread" to "101")
            waitText("/2")
            waitDescription(foldButton)
            val count = foldLabel().removePrefix("− ")
            fold(true)
            waitFor("the core told what is folded", 10_000) { kept() == 1 }
            scenario?.close()
            launch("thread" to "101")
            waitText("/1")
            waitText("+ $count")
            assertTrue("folded as it was left", second().isEmpty())
            fold(false)
            waitFor("the core told nothing is folded", 10_000) { kept() == 0 }
        } finally {
            kotlinx.coroutines.runBlocking {
                Core.settingSet("threads", "remember_folded", "null") }
        }
    }

    @Test
    fun aLikeTappedTwiceIsAskedOnce() {
        // a slow server and an impatient thumb: the second tap, the first still on its
        // way, sent the same request again (24.11). The made-up server takes 2 s and
        // counts what it was asked.
        launch("thread" to "101")
        waitText("/1")
        fun likes() = compose.onAllNodesWithContentDescription("Like").fetchSemanticsNodes().size
        fun unlikes() = compose.onAllNodesWithContentDescription("Unlike")
            .fetchSemanticsNodes().size
        waitFor("a like button", 20_000) { likes() + unlikes() > 0 }
        val what = if (likes() > 0) "Like" else "Unlike"  // (liked by an earlier run)
        val before = if (what == "Like") likes() else unlikes()
        kotlinx.coroutines.runBlocking { Core.demoHappen("slow", "favourite", "2") }
        var asked = "?"
        try {
            val button = compose.onAllNodesWithContentDescription(what).onFirst()
            button.performClick()
            button.performClick()
            waitFor("the like taken", 20_000) {
                (if (what == "Like") likes() else unlikes()) == before - 1 }
            Thread.sleep(3_000)  // (a second request would be on its way still)
        } finally {
            asked = kotlinx.coroutines.runBlocking {
                Core.demoHappen("slow", "favourite", "0") }.optString("id")
        }
        org.junit.Assert.assertEquals("requests to the server", "1", asked)
    }

    @Test
    fun allReadInTwoLanesInARowKeepsBoth() {
        // "Mark all read" waits 5 s for its Undo; the same in another lane within them
        // cancelled the first — that lane came back unread after a refresh (24.11)
        fun unread(): Map<String, Int> {
            val a = kotlinx.coroutines.runBlocking { Core.lanes()!! }
            return (0 until a.length()).associate {
                a.getJSONObject(it).let { o -> o.optString("name") to o.optInt("unread") } }
        }
        fun markAllRead() {
            // pressed again when the press was lost: right after a notification's intent
            // brings the app up, the screen being made anew — and for a moment two of
            // them, the one going too: onFirst() took its ⋮ and nothing opened (1 run in 8
            // on a local emulator, 13.12). Each try takes the next ⋮ found.
            var found = 0
            for (attempt in 0 until 4) {
                waitDescription("More: find", substring = true)
                compose.waitForIdle()
                val more = compose.onAllNodesWithContentDescription("More: find", substring = true)
                found = more.fetchSemanticsNodes().size
                more[attempt % found].performClick()
                try {
                    waitText("Mark all read", 8_000)
                    compose.onAllNodesWithText("Mark all read").onFirst().performClick()
                    return
                } catch (e: AssertionError) {
                    // the menu open, the item not yet (the lane's posts still coming): it
                    // comes into the open menu — wait on, don't press again
                    if (compose.onAllNodesWithText("Find").fetchSemanticsNodes().isNotEmpty()) {
                        waitText("Mark all read", 20_000)
                        compose.onAllNodesWithText("Mark all read").onFirst().performClick()
                        return
                    }
                }
            }
            throw AssertionError("no \"Mark all read\" after 4 presses on ⋮ ($found found)")
        }
        launch()
        overview()
        val stamp = System.currentTimeMillis()
        kotlinx.coroutines.runBlocking {
            // more than a screen of them: not read by being seen
            repeat(12) { Core.demoHappen("post", "101", "news $it for home $stamp") }
            repeat(12) { Core.demoHappen("mention", "101", "news $it for me $stamp") }
        }
        // the counts follow the posts a moment later; CI's emulator counts 11 of the 12
        // (twice, 24.11; 12 here) — what matters is more than a screen of news
        try {
            waitFor("Home's news counted", 30_000) { (unread()["home"] ?: 0) >= 8 }
        } catch (e: AssertionError) {
            throw AssertionError("Home has news: ${unread()}", e)
        }
        val now = unread()
        val other = listOf("to_me", "mentions", "replies").firstOrNull { (now[it] ?: 0) > 0 }
            ?: throw AssertionError("no lane took the mention: $now")
        scenario?.close()
        launch("lane" to "home")
        waitDescription("open now", substring = true)
        waitFor("a card", 90_000) { compose.onAllNodes(card).fetchSemanticsNodes().isNotEmpty() }
        markAllRead()
        // within the 5 s of Undo: the other lane (as a note's tap opens it), all read too
        val context = ApplicationProvider.getApplicationContext<Context>()
        context.startActivity(Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            .putExtra(Notifier.EXTRA_LANE, other).putExtra(Notifier.EXTRA_THREAD, ""))
        // (its news may be below the screen: the lane opens where it was left)
        waitFor("the other lane open", 20_000) {
            val open = compose.onAllNodesWithContentDescription("open now", substring = true)
                .fetchSemanticsNodes().map {
                    it.config.getOrNull(SemanticsProperties.ContentDescription)
                        ?.joinToString(" ") ?: "" }
            open.isNotEmpty() && open.none { it.startsWith("Home") }
        }
        markAllRead()
        waitFor("both lanes read", 30_000) {
            val u = unread()
            u["home"] == 0 && u[other] == 0
        }
    }

    @Test
    fun aReplyInAThreadStaysInSight() {
        launch("thread" to "101")
        waitText("/1")
        val words = "reply from the UI test " + System.currentTimeMillis()
        compose.onAllNodesWithContentDescription("Reply").onFirst().performClick()
        waitDescription("Send")
        compose.onAllNodes(hasSetTextAction()).onFirst().performTextInput(words)
        compose.onAllNodesWithContentDescription("Send").onFirst().performClick()
        // back in the thread, standing on what was just written — not thrown to the top
        waitText(words, 30_000)
        waitText("Thread")
    }

    @Test
    fun theEditorsEmojiAndPollAreThereAndLeadToTheSettings() {
        // 19.11: the language chip took its whole row, "Poll" and "☺ Emoji" beside it
        // squeezed to nothing — the emoji were nowhere to be found
        launch("thread" to "101")
        waitText("/1")
        compose.onAllNodesWithContentDescription("Reply").onFirst().performClick()
        waitDescription("Send")
        compose.waitForIdle()
        for (chip in listOf("☺ Emoji", "Poll")) {
            compose.onAllNodesWithText(chip).onFirst().performScrollTo()
                .assertIsDisplayed().assertWidthIsAtLeast(48.dp)
        }
        compose.onAllNodesWithText("☺ Emoji").onFirst().performClick()
        waitText("⚙ Emoji settings")
        compose.onAllNodesWithText("⚙ Emoji settings").onFirst().performClick()
        // the settings, searched for "emoji": since the Main/Advanced levels the hits come in
        // two chapters and the third option is below the screen — scrolled to as a hand would
        waitText("Settings")
        waitTextInList("Emoji in the feed at all", 90_000)
    }

    @Test
    fun theSwitcherFindsALaneByName() {
        launch("lane" to "home")
        waitDescription("open now", substring = true)  // the open lane's chip: its title
        compose.onAllNodesWithContentDescription("open now", substring = true).onFirst()
            .performClick()
        waitText("lane, list or #tag")                  // the switcher's search
        compose.onAllNodes(hasSetTextAction()).onFirst().performTextInput("Fed")
        waitText("Federated")
        compose.onAllNodesWithText("Federated").onFirst().performClick()
        waitText("Federated")
    }

    @Test
    fun aSettingGoesIntoTheConfigFile() {
        launch("settings" to true)
        waitText("Settings")
        waitText("Find a setting", 30_000)
        compose.onAllNodes(hasSetTextAction()).onFirst().performTextInput("command_line")
        waitText("window.command_line", 15_000)         // the search left that one card
        val file = File(ApplicationProvider.getApplicationContext<Context>().filesDir,
            "config/fedtail/demo/config.toml")
        val before = file.readText().contains("command_line = true")
        compose.onAllNodes(isToggleable()).onFirst().performClick()
        compose.waitUntil(15_000) { file.readText().contains("command_line = true") != before }
        // the switch shows what the file says now — only then back as it was
        val shown = if (before) isOff() else isOn()
        compose.waitUntil(15_000) {
            compose.onAllNodes(isToggleable() and shown).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onAllNodes(isToggleable()).onFirst().performClick()
        compose.waitUntil(15_000) { file.readText().contains("command_line = true") == before }
        assertTrue(file.readText().contains("[window]"))
    }

    @Test
    fun theTilesCanBeChanged() {
        launch()
        overview()
        compose.onAllNodesWithText("change").onFirst().performClick()
        waitText("✕")
        compose.onAllNodesWithText("✕").onFirst().performClick()  // the first tile goes
        waitText("PINNED")                              // a chosen order now (headings: caps)
        compose.onAllNodesWithText("done").onFirst().performClick()
        overview()
    }

    @Test
    fun theMenuOpensAPlaceOfTheWindows() {
        launch()
        overview()
        compose.onAllNodesWithContentDescription("More").onFirst().performClick()
        waitText("Places…", 15_000)
        compose.onAllNodesWithText("Places…").onFirst().performClick()
        waitText("Lists", 30_000)                      // common/places.py's ≡ menu
        compose.onAllNodesWithText("Search").onFirst().performClick()
        waitText("@user@server", 30_000)               // the search place's field
        back()
        waitText("Lists")
    }

    @Test
    fun aCardsMenuIsTheWindowsAndLeadsToTheProfile() {
        launch("thread" to "101")
        waitText("/1")
        // the sheet slides up (09.11: a sheet, not a drop-down)
        openSheet { compose.onAllNodesWithContentDescription("More").onFirst().performClick() }
        waitText("Reply with quote", 60_000)           // common/actions.menu's items
        compose.onAllNodesWithText("Profile of @", substring = true).onFirst()
            .performScrollTo().performClick()
        waitText("Posts and replies", 30_000)          // a profile: what of theirs to show
    }

    @Test
    fun aLongPressOnACardOpensItsMenu() {
        launch()
        overview()
        compose.onAllNodesWithText("Home").onFirst().performClick()
        waitFor("a card", 90_000) { compose.onAllNodes(card).fetchSemanticsNodes().isNotEmpty() }
        // the card's long click (its label "More"), not a tap: the menu, not the thread
        val held = card and androidx.compose.ui.test.SemanticsMatcher.keyIsDefined(
            SemanticsActions.OnLongClick)
        openSheet {
            compose.onAllNodes(held).onFirst().performSemanticsAction(SemanticsActions.OnLongClick)
        }
        waitText("Reply with quote", 60_000)
        assert(compose.onAllNodesWithText("/1").fetchSemanticsNodes().isEmpty())
    }

    @Test
    fun aLongPressOnAPictureGivesItsMenu() {
        // the windows' right click on a picture (common/actions.media_items): save, open,
        // copy, then the image searches (media.image_search) — not the post's menu
        launch("thread" to "104")
        val picture = androidx.compose.ui.test.SemanticsMatcher("the picture's long press") {
            it.config.getOrNull(SemanticsActions.OnLongClick)?.label == "Picture menu"
        }
        waitFor("a picture", 60_000) { compose.onAllNodes(picture).fetchSemanticsNodes().isNotEmpty() }
        compose.onAllNodes(picture).onFirst().performSemanticsAction(SemanticsActions.OnLongClick)
        compose.waitForIdle()
        waitText("Search for it — Google Lens", 30_000)
        waitText("Search for it — Yandex")
        assert(compose.onAllNodesWithText("Reply with quote").fetchSemanticsNodes().isEmpty())
    }

    @Test
    fun aRefreshKeepsThePlaceInTheLane() {
        launch("lane" to "home")
        waitDescription("open now", substring = true)
        waitFor("a card", 90_000) { compose.onAllNodes(card).fetchSemanticsNodes().isNotEmpty() }
        compose.waitForIdle()
        // what stands on screen now, and where: after ⟳ the same card, the same place
        val before = compose.onAllNodes(card).fetchSemanticsNodes()
            .map { it.boundsInRoot.top to it.config.getOrNull(SemanticsProperties.Text)?.joinToString() }
        laneMenu("Refresh")
        Thread.sleep(4_000)  // a round (the demo's server answers at once) and its reload
        compose.waitForIdle()
        val after = compose.onAllNodes(card).fetchSemanticsNodes()
            .map { it.boundsInRoot.top to it.config.getOrNull(SemanticsProperties.Text)?.joinToString() }
        val first = before.first()
        val same = after.firstOrNull { it.second == first.second }
        assertTrue("the card read before is gone: $before → $after", same != null)
        assertTrue("the lane jumped: ${first.first} → ${same!!.first}",
            kotlin.math.abs(same.first - first.first) < 2f)
    }

    @Test
    fun theArrowStaysAfterMarkAllRead() {
        // "Mark all read" left no arrow: the newest end was a long scroll away (02.11)
        launch("lane" to "home")
        waitDescription("open now", substring = true)
        waitFor("a card", 90_000) { compose.onAllNodes(card).fetchSemanticsNodes().isNotEmpty() }
        // "Mark all read" is in the lane's ⋮ now (09.11), undone within 5 s
        compose.onAllNodesWithContentDescription("More: find", substring = true).onFirst()
            .performClick()
        val all = compose.onAllNodesWithText("Mark all read")
        if (all.fetchSemanticsNodes().isNotEmpty()) all.onFirst().performClick()
        else compose.onAllNodesWithText("Find").onFirst().performClick()  // (menu closed)
        // the arrow shows where it leads somewhere (09.11): away from the newest end
        val newestUp = compose.onAllNodesWithContentDescription("Nothing new: to the newest")
        repeat(8) {
            if (newestUp.fetchSemanticsNodes().isNotEmpty()) return@repeat
            compose.onAllNodes(card).onFirst().performTouchInput { swipeDown() }
            compose.waitForIdle()
        }
        waitDescription("Nothing new: to the newest")
        compose.onAllNodesWithContentDescription("Nothing new: to the newest").onFirst().performClick()
        waitDescription("open now", substring = true)
    }

    @Test
    fun myProfileIsInTheMenu() {
        // the windows' "My profile": the phone had no way there but my own post (02.11)
        launch()
        overview()
        compose.onAllNodesWithContentDescription("More").onFirst().performClick()
        waitText("My profile", 15_000)
        compose.onAllNodesWithText("My profile").onFirst().performClick()
        waitText("Posts and replies", 30_000)          // a profile: what of theirs to show
    }

    @Test
    fun theInterfaceLanguageIsTheAppsToo() {
        // ui.language = "ru" on a phone in English: the core's words went Russian, the
        // app's own (its buttons, its menus) stayed English. Android 13+ only: before it
        // an app has no language of its own (the app says it follows a restart)
        org.junit.Assume.assumeTrue(android.os.Build.VERSION.SDK_INT >= 33)
        launch("lane" to "home")
        waitDescription("open now", substring = true)
        try {
            kotlinx.coroutines.runBlocking {
                Core.settingSet("ui", "language", "\"ru\"")
                Core.settingsApply()
            }
            scenario?.close()
            launch("lane" to "home")
            waitDescription("открыта сейчас", 60_000, substring = true)  // the lane's chip
        } finally {
            kotlinx.coroutines.runBlocking {
                Core.settingSet("ui", "language", "null")
                Core.settingsApply()
            }
            val context = ApplicationProvider.getApplicationContext<Context>()
            context.getSystemService(android.app.LocaleManager::class.java).applicationLocales =
                android.os.LocaleList.getEmptyLocaleList()
        }
    }

    @Test
    fun aRefusedTokenSaysSoAndLeadsToLoggingInAgain() {
        // the server revoked the token: the phone said nothing and every answer was 401
        launch("lane" to "home")
        waitDescription("open now", substring = true)
        kotlinx.coroutines.runBlocking { Core.demoHappen("token_refused", "", "") }
        waitText("The token is no longer accepted", 40_000)
        compose.onAllNodesWithText("Log in again…").onFirst().performClick()
        waitText("Account and server", 30_000)  // Accounts: "Log in again…" is there
    }

    @Test
    fun anAnsweredRequestKeepsThePlace() {
        // a follow request answered: the lane jumped to its start (02.11)
        launch("lane" to "activity")
        waitDescription("open now", substring = true)
        kotlinx.coroutines.runBlocking { Core.demoHappen("requests", "req", "20") }
        // the requests stand where they come in time: past the demo's posts of 2099, maybe
        // a long way down — swiped to (the lane jumping would take them off the screen)
        fun shownRequests() = compose.onAllNodes(hasText("@example.org", substring = true))
            .fetchSemanticsNodes().count { it.boundsInRoot.top > 0f }
        Thread.sleep(3_000)  // the round bringing them; new ones wait for ⟳ (reading.on_new)
        laneMenu("Refresh")
        Thread.sleep(3_000)
        // wherever they stand: down the lane first, then up (the order is the config's)
        for (up in listOf(true, false)) repeat(30) {
            if (shownRequests() >= 3) return@repeat
            compose.onAllNodes(hasScrollAction()).onFirst()
                .performTouchInput { if (up) swipeUp() else swipeDown() }
            compose.waitForIdle()
            Thread.sleep(300)
        }
        waitFor("the requests", 20_000) { shownRequests() >= 3 }
        Thread.sleep(1_000)
        fun names() = compose.onAllNodes(hasText("@example.org", substring = true))
            .fetchSemanticsNodes()
            .map { it.boundsInRoot.top to it.config.getOrNull(SemanticsProperties.Text)!!.joinToString() }
            .filter { it.first > 0f }.sortedBy { it.first }
        val before = names()
        val (at, answered) = before[0]  // the topmost request on screen
        val (was, under) = before[1]    // the row under it
        val buttons = compose.onAllNodesWithText("✔ approve")
        val shown = buttons.fetchSemanticsNodes()
        val i = shown.indices.filter { shown[it].boundsInRoot.top > at }
            .minBy { shown[it].boundsInRoot.top }  // its yes
        buttons[i].performClick()
        waitFor("$answered gone", 30_000) { names().none { it.second == answered } }
        Thread.sleep(2_000)
        compose.waitForIdle()
        val now = names().firstOrNull { it.second == under }
        assertTrue("$under left the screen: $before → ${names()}", now != null)
        // it stays, or takes the answered row's place: no more than a row's way
        assertTrue("the lane jumped: $under $was → ${now!!.first}",
            kotlin.math.abs(now.first - was) <= was - at + 4f)
    }

    @Test
    fun aListComesBackWhereItWasLeft() {
        // someone's followers, one opened, back: the list stood at its top again (103)
        launch()
        overview()
        scenario!!.onActivity {
            ViewModelProvider(it)[AppModel::class.java].openPage("people", "K", "followers")
        }
        waitText("reader0@", 60_000)
        val far = hasText("reader30@", substring = true)
        steady { compose.onAllNodes(hasScrollToNodeAction()).onFirst().performScrollToNode(far) }
        compose.waitForIdle()
        steady { compose.onAllNodes(far).onFirst().performClick() }
        waitText("Posts and replies", 30_000)          // their profile
        back()
        waitText("reader30@", 30_000)                  // where it was left…
        assertTrue("the list went back to its top",    // …not at its start
            steady { compose.onAllNodes(hasText("reader0@", substring = true))
                .fetchSemanticsNodes().none { it.boundsInRoot.top > 0f } })
    }

    @Test
    fun aPictureStandsWhereTheAuthorPutIt() {
        // feed.inline_images: the mountain post (demo) has its picture between two
        // sentences — text, the picture, text, top to bottom; the grid holds nothing more
        launch()
        overview()
        compose.onAllNodesWithText("Home").onFirst().performClick()
        waitDescription("open now", substring = true)
        // each a whole text node: a reply's context line quotes the post, cut
        val before = hasText("Есть в горах точки, откуда видно сразу три страны и весь хребет.")
        val after = hasText("Высота 2600 метров, дорога — только на полном приводе.")
        waitFor("the mountain post", 90_000) {
            runCatching { compose.onAllNodes(hasScrollToNodeAction()).onFirst()
                .performScrollToNode(before) }.isSuccess
        }
        compose.waitForIdle()
        steady { compose.onAllNodes(hasScrollToNodeAction()).onFirst().performScrollToNode(after) }
        compose.waitForIdle()
        fun top(m: androidx.compose.ui.test.SemanticsMatcher) = steady {
            compose.onAllNodes(m, useUnmergedTree = true).fetchSemanticsNodes()
                .firstOrNull()?.boundsInRoot?.top }
        val picture = androidx.compose.ui.test.hasContentDescription(
            "Горный хребет на закате", substring = true)
        waitFor("the three in view", 30_000) {
            top(before) != null && top(picture) != null && top(after) != null
        }
        val (a, b, c) = Triple(top(before)!!, top(picture)!!, top(after)!!)
        assertTrue("text, picture, text: $a $b $c", a < b && b < c)
        assertTrue("one picture, not two (a layout's grid holds the loose ones only)",
            compose.onAllNodes(picture, useUnmergedTree = true).fetchSemanticsNodes().size == 1)
    }
}
