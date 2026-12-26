package online.dmesg.fedtail

import android.content.Context
import com.chaquo.python.Python
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

/**
 * The Kotlin face of fedtail's core: every call goes to fedtail_android/bridge.py, takes
 * and gives plain values (JSON), and runs off the main thread — Python and the network
 * never block a frame. A call that failed answers {"error": "…"}: see [failed].
 */
object Core {
    private val bridge by lazy { Python.getInstance().getModule("fedtail_android.bridge") }

    private suspend fun call(name: String, vararg args: Any?): String =
        withContext(Dispatchers.IO) { bridge.callAttr(name, *args).toString() }

    private suspend fun obj(name: String, vararg args: Any?) = JSONObject(call(name, *args))

    fun failed(o: JSONObject): String? = if (o.has("error")) o.optString("error") else null

    /** The phone's facts go along: the log, the bug report and the issue say the phone. */
    suspend fun start(context: Context, lang: String, demo: Boolean): JSONObject = obj(
        "start", context.filesDir.absolutePath, context.cacheDir.absolutePath, lang, demo, true,
        deviceFacts(context).toString())

    suspend fun selfcheckSteps(): JSONArray = arr("selfcheck_steps")
    suspend fun selfcheckStep(name: String) = obj("selfcheck_step", name)
    suspend fun selfcheckReport(results: JSONArray, device: JSONObject) =
        obj("selfcheck_report", results.toString(), device.toString())

    suspend fun state() = obj("state")
    suspend fun loginBegin(server: String, proxy: String?) = obj("login_begin", server, proxy)
    suspend fun loginFinish(code: String, state: String?) = obj("login_finish", code, state)
    /** A line into the session log (the login's steps), for a report. */
    suspend fun note(text: String) = obj("note", text)
    suspend fun open() = obj("open")
    /** What the start waits for now, in words (no lock: answers while open() waits). */
    suspend fun stage() = obj("stage")
    /** null: the core said an error instead (it is being made anew — another language,
     *  another account): the screen keeps the lanes it has. Taken for a list, it closed
     *  the app (23.12). */
    suspend fun lanes(): JSONArray? = listOrNull(call("lanes"))
    suspend fun lane(name: String, keep: Boolean) = obj("lane", name, keep)
    suspend fun hub() = obj("hub")
    suspend fun older(name: String, ahead: Boolean = false) = obj("older", name, ahead)
    suspend fun laneSet(body: JSONObject) = obj("lane_set", body.toString())
    suspend fun find(name: String, q: String) = obj("find", name, q)
    suspend fun findEverywhere(q: String) = obj("find_everywhere", q)
    suspend fun findDeeper(name: String, q: String) = obj("find_deeper", name, q)
    suspend fun reveal(name: String, index: Int) = obj("reveal", name, index)
    /** The demo world only (androidTest): someone answers a post, a round brings it. */
    suspend fun demoHappen(what: String, target: String, text: String) =
        obj("demo_happen", what, target, text)
    suspend fun quoteLines(text: String) = obj("quote_lines", text)
    suspend fun announcements() = obj("announcements")
    suspend fun announcementDismiss(id: String) = obj("announcement_dismiss", id)
    suspend fun askAnswer(n: Int, yes: Boolean) = obj("ask_answer", n, yes)
    suspend fun announcementReact(id: String, name: String, on: Boolean) =
        obj("announcement_react", id, name, on)
    suspend fun pollRefresh(id: String) = obj("poll_refresh", id)
    suspend fun placeAct(
        act: List<String>, confirmed: Boolean, values: JSONObject? = null, answer: String? = null,
    ) = obj("place_act", JSONArray(act).toString(), confirmed, values?.toString(), answer)

    /** The bridge's answer as a list; null — it said an error ({"error": …}). */
    internal fun listOrNull(text: String): JSONArray? =
        if (text.trimStart().startsWith("[")) JSONArray(text) else null

    /** A list from the bridge; an error instead — an empty one. */
    private suspend fun arr(name: String, vararg args: Any?): JSONArray =
        listOrNull(call(name, *args)) ?: JSONArray()

    // every place of the windows' ≡ menu, as data (common/places.py)
    suspend fun places(): JSONArray = arr("places")
    suspend fun page(name: String, arg: String, tab: String, cursor: String) =
        obj("page", name, arg, tab, cursor)

    // a card's ⋯ as the windows have it; each item done their way (common/links.py)
    suspend fun postMenu(id: String, sheet: Boolean = false, row: String? = null) =
        obj("post_menu", id, sheet, row)
    suspend fun link(url: String, confirmed: Boolean, chosen: JSONObject?,
                     shown: List<String> = emptyList()) =
        obj("link", url, confirmed, chosen?.toString(), JSONArray(shown).toString())

    // a profile and its buttons (common/profile.py)
    suspend fun account(id: String, show: String?) = obj("account", id, show)
    /** A #tag's menu (common/links.tag_menu): {"items": [{label, url}]}. */
    suspend fun tagMenu(url: String, click: Boolean = false) = obj("tag_menu", url, click)
    /** A picture's menu (common/actions.media_items): {"items": [{kind, label, url, text}]}. */
    suspend fun mediaMenu(id: String, i: Int) = obj("media_menu", id, i)
    suspend fun accountMore(id: String, show: String?, maxId: String, cursor: String) =
        obj("account_more", id, show, maxId, cursor)
    suspend fun profileAct(id: String, key: String, answer: String?, confirmed: Boolean,
                           chosen: JSONObject?) =
        obj("profile_act", id, key, answer, confirmed, chosen?.toString())

    // writing: attachments, polls, what the editor knows
    suspend fun upload(path: String, name: String) = obj("upload", path, name)
    suspend fun vote(id: String, choices: List<Int>) = obj("vote", id, JSONArray(choices).toString())
    suspend fun editor() = obj("editor")
    suspend fun complete(before: String) = obj("complete", before)
    suspend fun emojiList(words: String = "") = obj("emoji_list", words)
    suspend fun composeCheck(body: JSONObject) = obj("compose_check", body.toString())
    suspend fun formatText(name: String, text: String, start: Int, end: Int) = obj(
        "format_text", JSONObject().put("name", name).put("text", text).put("start", start)
            .put("end", end).toString())
    suspend fun addLanguage(code: String) = obj("add_language", code)
    suspend fun picturesChoice(text: String) = obj("pictures_choice", text)
    /** "Edit the picture…": the core draws the edit (common/imageedit) → {png: base64, …}. */
    suspend fun imagePreview(token: String, edit: JSONObject, side: Int) = obj(
        "image_preview", JSONObject().put("token", token).put("edit", edit).put("side", side)
            .toString())
    /** The edit done: the edited copy's {token, size, png, …} (the same token: nothing done). */
    suspend fun imageApply(token: String, edit: JSONObject) = obj(
        "image_apply", JSONObject().put("token", token).put("edit", edit).toString())
    suspend fun textFile(sid: String, i: Int) = obj("text_file", sid, i)
    suspend fun draftStart(replyTo: String, quote: String = "", edit: String = "",
                           invite: Boolean = false) =
        obj("draft_start", replyTo, quote, edit, invite)
    suspend fun draftAside(key: String, snap: JSONObject? = null) =
        obj("draft_aside", key, snap?.toString())
    suspend fun draftShelvable(key: String) = obj("draft_shelvable", key)
    suspend fun draftShelve(key: String, snap: JSONObject) =
        obj("draft_shelve", key, snap.toString())
    suspend fun draftsWaiting(key: String) = obj("drafts_waiting", key)
    suspend fun draftSave(key: String, snap: JSONObject) = obj("draft_save", key, snap.toString())
    suspend fun draftBack(at: String) = obj("draft_back", at)
    suspend fun draftDrop(key: String) = obj("draft_drop", key)
    suspend fun preview(body: JSONObject) = obj("preview", body.toString())
    // the shade: the windows' notes, while open and from a round in the background
    suspend fun theme() = obj("theme")
    suspend fun pictures() = obj("pictures")
    suspend fun merge(on: Boolean) = obj("merge", on)
    suspend fun actAs(id: String, tag: String, action: String) = obj("act_as", id, tag, action)
    suspend fun themes() = obj("themes")
    suspend fun tryTheme(name: String) = obj("try_theme", name)
    suspend fun themeSave() = obj("theme_save")
    suspend fun themeAdd(path: String, replace: Boolean) = obj("theme_add", path, replace)
    suspend fun pushOn(endpoint: String, key: String, auth: String) = obj("push_on", endpoint, key, auth)
    suspend fun pushOff() = obj("push_off")
    suspend fun notes(since: Int, looking: String = "") = obj("notes", since, looking)
    suspend fun ready(context: Context, lang: String) =
        obj("ready", context.filesDir.absolutePath, context.cacheDir.absolutePath, lang)
    suspend fun backgroundRound(since: Int) = obj("background_round", since)
    suspend fun pin(names: List<String>) = obj("pin", JSONArray(names).toString())
    suspend fun commandPreview(line: String) = obj("command_preview", line)
    suspend fun command(line: String, confirmed: Boolean) = obj("command", line, confirmed)
    suspend fun commandHistory() = obj("command_history")
    suspend fun read(ids: List<String>) = obj("read", JSONArray(ids).toString())
    /** Which cards are read now, by the windows' rule (common/lane.seen). */
    suspend fun seen(cards: JSONArray, vtop: Int, vbottom: Int, atEnd: Boolean,
                     glimpsed: Collection<String>) =
        obj("seen", cards.toString(), vtop, vbottom, atEnd, JSONArray(glimpsed).toString())
    suspend fun stood(lane: String, key: String, end: Boolean) = obj("stood", lane, key, end)
    suspend fun onScreen(ids: List<String>) = obj("on_screen", JSONArray(ids).toString())
    suspend fun laneRead(name: String) = obj("lane_read", name)
    suspend fun laneClear(name: String, confirmed: Boolean) = obj("lane_clear", name, confirmed)
    suspend fun refresh() = obj("refresh")
    suspend fun pause(on: Boolean) = obj("pause", on)
    /** The phone asks to spare memory (onTrimMemory): phone.free_memory says what goes. */
    suspend fun trimMemory(level: Int) = obj("trim_memory", level)
    suspend fun network(wifi: Boolean) = obj("network", wifi)
    suspend fun thread(id: String, at: String = "post") = obj("thread", id, at)
    suspend fun threadProgress(id: String) = obj("thread_progress", id)
    suspend fun threadFold(root: String, ids: String) = obj("thread_fold", root, ids)
    suspend fun post(body: JSONObject) = obj("post", body.toString())
    suspend fun act(action: String, id: String) = obj("act", action, id)
    suspend fun menu(id: String) = obj("menu", id)
    suspend fun threadAct(action: String, id: String) = obj("thread_act", action, id)
    suspend fun resolve(url: String) = obj("resolve", url)
    suspend fun settings() = obj("settings")
    suspend fun settingSet(section: String, key: String, json: String) =
        obj("setting_set", section, key, json)
    suspend fun settingsLook(name: String) = obj("settings_look", name)
    suspend fun settingsApply() = obj("settings_apply")
    suspend fun settingsUpdate() = obj("settings_update")
    suspend fun configText() = obj("config_text")
    suspend fun configSave(text: String) = obj("config_save", text)
    /** The overview's line: "⟳ updating the lanes…", "updated at 14:32". */
    suspend fun status() = obj("status")

    /** Blocks up to [seconds] for a change in the lanes; → the version now. */
    suspend fun waitChange(since: Int, seconds: Int): Int =
        withContext(Dispatchers.IO) {
            // the one call that isn't answered through _answer: an exception of the core
            // here (it restarted meanwhile: all accounts in one, a config saved) would
            // go up the watcher's coroutine and take the app down
            try {
                bridge.callAttr("wait", since, seconds).toInt()
            } catch (e: Exception) {
                Thread.sleep(1000)  // (not a busy loop while it keeps failing)
                since
            }
        }
}
