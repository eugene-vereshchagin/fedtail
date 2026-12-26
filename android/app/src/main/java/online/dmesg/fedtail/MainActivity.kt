package online.dmesg.fedtail

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.core.content.FileProvider
import java.io.File

/**
 * The one window: the overview of lanes, a lane, and what opens over it (Screens.kt).
 */
class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // demo: the made-up world of fedtail's screenshots (CI's emulator), dev builds only
        val demo = BuildConfig.DEV_TOOLS && intent.getBooleanExtra("demo", false)
        // a note tapped in the shade: its thread or lane (any build); the demo's own extras
        val noteThread = intent.getStringExtra(Notifier.EXTRA_THREAD)?.takeIf { it.isNotBlank() }
        val noteLane = intent.getStringExtra(Notifier.EXTRA_LANE)?.takeIf { it.isNotBlank() }
        model.start(demo,
            openThread = noteThread ?: if (demo) intent.getStringExtra("thread") else null,
            openLane = noteLane ?: if (demo) intent.getStringExtra("lane") else null,
            openSettings = demo && intent.getBooleanExtra("settings", false),
            openPage = if (demo) intent.getStringExtra("page") else null,
            openProfile = if (demo) intent.getStringExtra("profile") else null,
            openCompose = demo && intent.getBooleanExtra("compose", false))
        // the intent that started it, once: turned on its side the activity is made anew
        // with the same one — a shared link opened its thread again, a login's code
        // (spent already) was handed in again and left an error
        if (savedInstanceState == null) {
            handleLogin(intent)
            handleShared(intent)
        }
        if (!demo) askToNotify()  // the demo (CI's emulator): no system dialog over the screens
        // the demo's own: square corners and the relief, for CI's photograph of them
        val shapeShot = if (demo && intent.getBooleanExtra("square_relief", false))
            Shape(square = true, relief = true) else null
        setContent {
            FedtailTheme(model.themeColors, model.themeLight, model.themeFont, model.themeScale,
                model.themePictures, shapeShot ?: model.themeShape) {
                App(model, openBrowser = { url -> view(url) }, share = { path -> shareFile(path) })
            }
        }
    }

    /** A link to the app that opens it: a browser, or a magnet:, gemini:, xmpp: link's
     *  own app — none on the phone, Android threw and fedtail closed (21.11). */
    private fun view(url: String) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (e: ActivityNotFoundException) {
            Toast.makeText(this, getString(R.string.no_app_for_link), Toast.LENGTH_SHORT).show()
        }
    }

    /** The self-check's report to a messenger, mail or files: the system's share sheet. */
    private fun shareFile(path: String) {
        val uri = FileProvider.getUriForFile(this, "${BuildConfig.APPLICATION_ID}.files", File(path))
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "application/gzip"
            putExtra(Intent.EXTRA_STREAM, uri)
            putExtra(Intent.EXTRA_SUBJECT, File(path).name)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        startActivity(Intent.createChooser(send, null))
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleLogin(intent)
        handleShared(intent)
        val thread = intent.getStringExtra(Notifier.EXTRA_THREAD)
        val lane = intent.getStringExtra(Notifier.EXTRA_LANE)
        if (thread != null || lane != null) model.openFromNote(lane, thread)
    }

    private val notifyAsk = registerForActivityResult(
        ActivityResultContracts.RequestPermission()) { /* the shade works from now, or not */ }

    /** The shade needs a yes (Android 13+): asked once; "no" stays no until the settings. */
    private fun askToNotify() {
        if (Notifier.allowed(this)) return
        val prefs = getSharedPreferences("app", MODE_PRIVATE)
        if (prefs.getBoolean("asked_notify", false)) return
        prefs.edit().putBoolean("asked_notify", true).apply()
        notifyAsk.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    /** A link or words another app handed over (Share, or text selected → fedtail). */
    private fun handleShared(intent: Intent?) {
        val text = when (intent?.action) {
            Intent.ACTION_SEND -> intent.getStringExtra(Intent.EXTRA_TEXT)
            Intent.ACTION_PROCESS_TEXT -> intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)?.toString()
            else -> null
        } ?: return
        // (through the model's own way to the browser, set anew by every screen drawn: a
        // lambda of this activity kept there outlived it after a turn)
        model.openShared(text) { url -> model.browse(url) }
    }

    /** fedtail://oauth?code=… — the server sends the browser back here after "allow". */
    private fun handleLogin(intent: Intent?) {
        val data = intent?.data ?: return
        if (data.scheme != "fedtail" || data.host != "oauth") return
        val code = data.getQueryParameter("code")
        model.loginNote("back from the browser: code=${code != null}")
        // (no state is "", not null: null says a person typed the code)
        if (code != null) model.finishLogin(code, data.getQueryParameter("state") ?: "")
        else (data.getQueryParameter("error_description") ?: data.getQueryParameter("error"))
            ?.let { model.loginRefused(it) }
    }

    override fun onStart() {
        super.onStart()
        Notifier.visible = true
        model.onForeground()
    }

    override fun onStop() {
        Notifier.visible = false
        model.onBackground()
        super.onStop()
    }

    // the phone asks to spare memory (out of sight, or short of it): the core decides
    // what goes (phone.free_memory); Coil's picture cache trims itself
    override fun onTrimMemory(level: Int) {
        super.onTrimMemory(level)
        model.trimMemory(level)
    }
}
