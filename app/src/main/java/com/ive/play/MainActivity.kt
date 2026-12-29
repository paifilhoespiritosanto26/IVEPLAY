package com.ive.play

import android.app.Activity
import android.os.Bundle
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.widget.*
import androidx.media3.common.MediaItem
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import org.json.JSONArray
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import kotlin.concurrent.thread

class MainActivity : Activity() {
    private var activationController: IveActivationController? = null
    @Volatile private var licenseUntil = 0L
    private val licenseHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private val licenseWorker = java.util.concurrent.Executors.newSingleThreadExecutor()
    private var licenseGeneration = 0
    private var licenseChecking = false
    private fun licenseValid() = android.os.SystemClock.elapsedRealtime() < licenseUntil
    private val licenseWatch = object : Runnable {
        override fun run() {
            if (isDestroyed || isFinishing || activationController != null) return
            if (!licenseValid()) { revokeLicense(); return }
            if (!licenseChecking) {
                licenseChecking = true
                val generation = licenseGeneration
                licenseWorker.execute {
                    val started = android.os.SystemClock.elapsedRealtime()
                    val deadline = try {
                        val state = licensingClient().status()
                        IveLicensePolicy.deadline(state.getString("mac"), state.getBoolean("active"),
                            state.getBoolean("blocked"), state.getLong("expires_at"), state.getLong("server_time"), started)
                    } catch (_: Exception) { 0L }
                    runOnUiThread {
                        if (generation != licenseGeneration || isDestroyed || isFinishing) return@runOnUiThread
                        licenseChecking = false
                        licenseUntil = deadline
                        if (!licenseValid()) revokeLicense()
                    }
                }
            }
            licenseHandler.postDelayed(this, 5000L)
        }
    }
    private fun revokeLicense() {
        licenseUntil = 0L
        licenseGeneration++
        licenseChecking = false
        licenseHandler.removeCallbacks(licenseWatch)
        player?.release(); player = null
        catalogSession++
        pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear()
        items.clear(); apiBase = ""; streamBase = ""; streamCredentials = ""
        xtreamLogin(auto=true)
    }
    private fun requireLicense(): Boolean {
        if (licenseValid()) return true
        revokeLicense()
        return false
    }
    private val bg = Color.rgb(9, 9, 12)
    private val panel = Color.rgb(25, 25, 29)
    private val orange = Color.rgb(255, 104, 22)
    private val muted = Color.rgb(175, 175, 185)
    private lateinit var root: LinearLayout
    private var player: ExoPlayer? = null
    private val items = mutableListOf<MediaEntry>()
    private val favorites = linkedSetOf<String>()
    private val history = mutableListOf<String>()
    private var drawerOpen = false
    private var currentPage = "Início"
    private var apiBase = ""
    private var streamBase = ""
    private var streamCredentials = ""

    data class MediaEntry(val name: String, val url: String, val group: String, val kind: String = "TV ao Vivo", val seriesId: String = "", val streamId: String = "", val artwork: String = "", val description: String = "")

    private val enrollmentProvider by lazy {
        val appId = BuildConfig.ENROLLMENT_FIREBASE_APP_ID
        val apiKey = BuildConfig.ENROLLMENT_FIREBASE_API_KEY
        val senderId = BuildConfig.ENROLLMENT_FIREBASE_SENDER_ID
        if ((!BuildConfig.DEBUG && BuildConfig.LICENSE_PILOT_URL != "https://iveplay-painel-homologacao.onrender.com") || appId.isBlank() || apiKey.isBlank() || senderId.isBlank()) {
            throw LicenseUnavailableException()
        }
        val app = synchronized(com.google.firebase.FirebaseApp::class.java) {
            com.google.firebase.FirebaseApp.getApps(applicationContext)
                .firstOrNull { it.name == "iveplay-enrollment" }
                ?: com.google.firebase.FirebaseApp.initializeApp(
                    applicationContext,
                    com.google.firebase.FirebaseOptions.Builder()
                        .setProjectId("iveplay")
                        .setApplicationId(appId)
                        .setApiKey(apiKey)
                        .setGcmSenderId(senderId)
                        .build(),
                    "iveplay-enrollment"
                )
        }
        require(app.options.projectId == "iveplay" &&
            app.options.applicationId == appId &&
            app.options.apiKey == apiKey &&
            app.options.gcmSenderId == senderId) { "Unexpected Firebase configuration" }
        com.google.firebase.appcheck.FirebaseAppCheck.getInstance(app)
            .installAppCheckProviderFactory(
                com.google.firebase.appcheck.playintegrity.PlayIntegrityAppCheckProviderFactory.getInstance()
            )
        firebaseLimitedUseEnrollmentProvider(app)
    }

    private fun licensingClient(): IveLicenseClient =
        IveLicenseClient(this, BuildConfig.LICENSE_PILOT_URL, "original") { enrollmentProvider.invoke() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        favorites.addAll(getPreferences(MODE_PRIVATE).getStringSet("favorites", emptySet()) ?: emptySet())
        history.addAll(getPreferences(MODE_PRIVATE).getString("history", "")!!.split("\n").filter { it.isNotBlank() })
        xtreamLogin(auto=true)
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()
    private fun shape(color: Int, radius: Int = 14, border: Int? = null): GradientDrawable =
        GradientDrawable().apply {
            setColor(color)
            cornerRadius = dp(radius).toFloat()
            if (border != null) setStroke(dp(1), border)
        }

    private fun text(value: String, size: Float = 16f, bold: Boolean = false, color: Int = Color.WHITE): TextView =
        TextView(this).apply {
            this.text = value
            textSize = size
            setTextColor(color)
            if (bold) typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER_VERTICAL
        }

    private fun gap(height: Int) { root.addView(View(this), LinearLayout.LayoutParams(1, dp(height))) }
    private fun toast(value: String) = Toast.makeText(this, value, Toast.LENGTH_LONG).show()

    private fun begin(page: String, menu: Boolean = true, fixedPanel: Boolean = false) {
        activationController?.close(); activationController=null
        episodeQueue=emptyList(); episodeStarter=null
        if (fullscreenLayer != null) exitFullScreen()
        else if (fullScreenPlayback) {
            fullScreenPlayback = false
            immersivePlayback(false)
        }
        player?.release()
        player = null
        currentPage = page
        val screenDirection = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        if (requestedOrientation != screenDirection) requestedOrientation = screenDirection
        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(30))
            setBackgroundColor(bg)
        }
        root.setBackgroundColor(Color.TRANSPARENT)
        val backdrop = FrameLayout(this).apply { setBackgroundColor(bg) }
        backdrop.addView(ImageView(this).apply {
            setImageResource(R.drawable.ive_background)
            scaleType = ImageView.ScaleType.CENTER_CROP
            alpha = if (page == "Início") 0.58f else 0.20f
        }, FrameLayout.LayoutParams(-1,-1))
        if (fixedPanel) backdrop.addView(root, FrameLayout.LayoutParams(-1,-1)) else {
            val scroll = ScrollView(this).apply { isFillViewport = true; addView(root) }
            backdrop.addView(scroll, FrameLayout.LayoutParams(-1,-1))
        }
        setContentView(backdrop)
        if (menu) header(page)
    }

    private fun categoryBackButton(): TextView = text("←", 26f, true, Color.WHITE).apply {
        gravity = Gravity.CENTER
        contentDescription = "Voltar para o início"
        background = android.graphics.drawable.StateListDrawable().apply {
            addState(intArrayOf(android.R.attr.state_pressed), shape(Color.rgb(100,35,55), 6, Color.WHITE))
            addState(intArrayOf(android.R.attr.state_focused), shape(Color.rgb(100,35,55), 6, Color.WHITE))
            addState(intArrayOf(), shape(Color.rgb(25,18,35), 6, orange))
        }
        isEnabled = true
        isClickable = true
        isFocusable = true
        setOnClickListener {
            (getSystemService(INPUT_METHOD_SERVICE) as? android.view.inputmethod.InputMethodManager)?.hideSoftInputFromWindow(windowToken,0)
            navigate("Início")
        }
    }

    private fun settingsShortcut(): TextView = text("⚙ Ajustes",14f,true,Color.WHITE).apply {
        gravity = Gravity.CENTER
        contentDescription = "Configurações"
        background = android.graphics.drawable.StateListDrawable().apply {
            addState(intArrayOf(android.R.attr.state_focused), shape(Color.rgb(165,65,12),8,Color.WHITE))
            addState(intArrayOf(), shape(panel,8,orange))
        }
        isFocusable = true
        isClickable = true
        setOnClickListener { drawerOpen=false; settings() }
    }

    private fun header(page: String) {
        val compact = page in listOf("TV ao Vivo", "Filmes", "Séries", "Esportes", "Infantil")
        val barHeight = if (compact) 36 else 48
        val bar = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        if(page != "Início") bar.addView(categoryBackButton(),LinearLayout.LayoutParams(dp(42),dp(38)))
        val menuButton = text("☰", 28f, true, orange).apply {
            gravity = Gravity.CENTER
            setOnClickListener { drawerOpen = !drawerOpen; if (drawerOpen) showMenu() else navigate(currentPage) }
        }
        bar.addView(menuButton, LinearLayout.LayoutParams(dp(barHeight), dp(barHeight)))
        bar.addView(ImageView(this).apply { setImageResource(R.drawable.ive_brand); scaleType = ImageView.ScaleType.FIT_START; contentDescription = "IVEPLAY ORIGINAL" }, LinearLayout.LayoutParams(0, dp(barHeight), 1f))
        bar.addView(text("⌕", 30f, true).apply {
            gravity = Gravity.CENTER
            setOnClickListener { catalog("Buscar") }
        }, LinearLayout.LayoutParams(dp(barHeight), dp(barHeight)))
        if(page != "Configurações") bar.addView(settingsShortcut(),LinearLayout.LayoutParams(dp(104),dp(barHeight)).apply { leftMargin=dp(4) })
        root.addView(bar)
        if (page != "Início" && !compact) {
            root.addView(text(page, 24f, true).apply { setPadding(0, dp(10), 0, dp(12)) })
        }
    }

    private fun button(title: String, color: Int = orange, action: () -> Unit) {
        val view = text(title, 15f, true).apply {
            gravity = Gravity.CENTER
            background = android.graphics.drawable.StateListDrawable().apply { addState(intArrayOf(android.R.attr.state_focused), shape(Color.rgb(165, 65, 12), 14, Color.WHITE)); addState(intArrayOf(), shape(color, 14, orange)) }
            isFocusable = true
            setOnClickListener { action() }
        }
        root.addView(view, LinearLayout.LayoutParams(-1, dp(48)).apply { bottomMargin = dp(10) })
    }

    private fun field(hint: String, password: Boolean = false): EditText {
        val input = EditText(this).apply {
            this.hint = hint
            setTextColor(Color.WHITE)
            setHintTextColor(muted)
            textSize = 15f
            setSingleLine(true)
            setPadding(dp(14), 0, dp(14), 0)
            background = shape(panel, 10, orange)
            if (password) inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        root.addView(input, LinearLayout.LayoutParams(-1, dp(52)).apply { bottomMargin = dp(12) })
        return input
    }

    private fun showMenu() {
        begin("Menu", false)
        root.addView(text("IVEPLAY  •  MENU", 24f, true, orange))
        gap(16)
        listOf("Início", "TV ao Vivo", "Filmes", "Séries", "Esportes", "Infantil", "Favoritos", "Histórico", "Buscar", "Configurações").forEach { page ->
            button(page, if (page == currentPage) orange else panel) { drawerOpen = false; navigate(page) }
        }
    }

    private fun navigate(page: String) {
        when (page) {
            "Início" -> home()
            "Configurações" -> settings()
            else -> catalog(page)
        }
    }

    private val epgExecutor = java.util.concurrent.Executors.newFixedThreadPool(2)

    private fun imperialBanner(radius: Int): android.graphics.drawable.Drawable {
        val r = dp(radius).toFloat()
        val outer = GradientDrawable(GradientDrawable.Orientation.TL_BR,
            intArrayOf(Color.rgb(255,218,120), Color.rgb(255,132,18), Color.rgb(115,47,7), Color.rgb(255,190,65), Color.rgb(255,107,12))).apply { cornerRadius = r }
        val inner = GradientDrawable(GradientDrawable.Orientation.TL_BR,
            intArrayOf(Color.rgb(74,40,19), Color.rgb(15,13,14), Color.rgb(33,24,21), Color.rgb(68,32,12))).apply {
            cornerRadius = (r-dp(2)).coerceAtLeast(0f)
            setStroke(dp(1), Color.rgb(126,75,28))
        }
        return android.graphics.drawable.LayerDrawable(arrayOf(outer, inner)).apply {
            setLayerInset(1, dp(2), dp(2), dp(2), dp(2))
        }
    }

    private fun home() {
        if (!requireLicense()) return
        begin("Início")
        gap(4)
        root.addView(text("Categorias", 21f, true))
        gap(10)
        val categories = listOf(
            Triple("📺 TV ao Vivo", "TV ao Vivo", Color.rgb(155, 45, 18)),
            Triple("🎬 Filmes", "Filmes", Color.rgb(20, 76, 145)),
            Triple("🎞 Séries", "Séries", Color.rgb(96, 43, 138)),
            Triple("⚽ Esportes", "Esportes", Color.rgb(27, 112, 64)),
            Triple("🧸 Infantil", "Infantil", Color.rgb(158, 83, 27))
        )
        val categoryRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        categories.forEach { (label, page, color) ->
            val tile = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER
                isFocusable = true
                setOnClickListener { catalog(page) }
            }
            val icon = text(label.substringBefore(" "), 48f, true).apply {
                gravity = Gravity.CENTER
                background = GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(Color.argb(210,Color.red(color),Color.green(color),Color.blue(color)))
                    setStroke(dp(2), color)
                }
            }
            tile.addView(icon, LinearLayout.LayoutParams(dp(108),dp(108)))
            tile.addView(text(page,14f,true).apply { gravity = Gravity.CENTER; setPadding(0,dp(5),0,0) })
            categoryRow.addView(tile,LinearLayout.LayoutParams(0,dp(148),1f))
        }
        root.addView(categoryRow)
        gap(10)
        val hero = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(6), dp(18), dp(10))
            background = GradientDrawable(GradientDrawable.Orientation.TL_BR,
                intArrayOf(Color.argb(110,90,26,9), Color.argb(110,25,12,15), Color.argb(145,7,7,9))).apply { cornerRadius = dp(20).toFloat() }
        }
        hero.addView(text("Seu entretenimento em um só lugar", 13f, false, muted))
        hero.addView(text("TV ao vivo • Filmes • Séries", 14f, false, Color.WHITE).apply { setPadding(0, dp(3), 0, dp(3)) })
        hero.addView(text("PROGRAMAÇÃO ESPORTIVA EM DESTAQUE", 19f, true, orange).apply { setPadding(0, dp(6), 0, dp(5)) })
        val sports = filtered("Esportes").filter { it.kind == "TV ao Vivo" }.take(6)
        val api = apiBase
        if (sports.isEmpty()) hero.addView(text("Nenhum canal esportivo disponível.", 14f, false, muted))
        val sportStrip = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        sports.forEach { entry ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(12), dp(8), dp(12), dp(8))
                background = imperialBanner(10)
                isFocusable = true
                setOnClickListener { play(entry) }
            }
            if (validUrl(entry.artwork)) artwork(entry,row,48) else row.addView(text("⚽", 27f, true, orange).apply { gravity = Gravity.CENTER })
            val program = text("Programação indisponível", 13f, true).apply { maxLines = 3 }
            row.addView(program)
            row.addView(text("▶  " + entry.name, 13f, false, muted))
            sportStrip.addView(row, LinearLayout.LayoutParams(dp(148),dp(154)).apply { rightMargin = dp(9) })
            if (api.isNotBlank() && entry.streamId.isNotBlank()) epgExecutor.execute {
                try {
                    val id = URLEncoder.encode(entry.streamId, "UTF-8")
                    val json = org.json.JSONObject(download("$api&action=get_short_epg&stream_id=$id&limit=4"))
                    val list = json.optJSONArray("epg_listings") ?: JSONArray()
                    val now = System.currentTimeMillis() / 1000
                    val candidates = (0 until list.length()).mapNotNull { list.optJSONObject(it) }
                    val current = candidates.firstOrNull { it.optString("start_timestamp").toLongOrNull()?.let { t -> t <= now } == true && it.optString("stop_timestamp").toLongOrNull()?.let { t -> t > now } == true }
                    val event = current ?: candidates.filter { (it.optString("start_timestamp").toLongOrNull() ?: 0L) > now }.minByOrNull { it.optString("start_timestamp").toLongOrNull() ?: Long.MAX_VALUE }
                    if (event != null) {
                        val raw = event.optString("title")
                        val title = try { String(android.util.Base64.decode(raw, android.util.Base64.DEFAULT), Charsets.UTF_8).takeIf { it.isNotBlank() && !it.contains('�') && it.none { c -> c.isISOControl() } } ?: raw } catch (_: Exception) { raw }
                        val ts = event.optString("start_timestamp").toLongOrNull()
                        val hour = ts?.let { java.text.SimpleDateFormat("HH:mm", java.util.Locale.getDefault()).format(java.util.Date(it * 1000)) } ?: ""
                        val label = if (current != null) "AO VIVO" else hour
                        runOnUiThread { if (program.isAttachedToWindow && title.isNotBlank()) program.text = "$label  •  $title" }
                    }
                } catch (_: Exception) {}
            }
        }
        hero.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(sportStrip) })
        root.addView(hero)
        gap(18)
        homeHighlights = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(homeHighlights)
        if (items.isEmpty()) {
            root.addView(text("Conecte seu servidor autorizado para mostrar canais, filmes e séries.", 15f, false, muted))
            gap(12)
            button("ENTRAR COM XTREAM CODES") { xtreamLogin() }
        } else refreshHomeHighlights()
        gap(20)
        root.addView(text("Assista no celular, Android TV ou TV Box", 13f, false, muted).apply { gravity = Gravity.CENTER })
    }

    private var homeHighlights: LinearLayout? = null

    private fun refreshHomeHighlights() {
        val highlights = homeHighlights ?: return
        highlights.removeAllViews()
            listOf("TV ao Vivo", "Filmes", "Séries", "Esportes", "Infantil").forEach { kind ->
                val matching = filtered(kind).take(8)
                if (matching.isNotEmpty()) {
                    highlights.addView(View(this), LinearLayout.LayoutParams(1,dp(14)))
                    highlights.addView(text(if (kind == "TV ao Vivo") "Canais ao Vivo" else "$kind em Destaque", 20f, true))
                    highlights.addView(View(this), LinearLayout.LayoutParams(1,dp(8)))
                    val strip = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                    matching.forEach { entry ->
                        val card = LinearLayout(this).apply {
                            orientation = LinearLayout.VERTICAL
                            gravity = Gravity.CENTER
                            setPadding(dp(8), dp(8), dp(8), dp(8))
                            background = imperialBanner(12)
                            setOnClickListener { if (entry.kind == "Séries") catalog("Séries") else play(entry) }
                        }
                        if (validUrl(entry.artwork)) artwork(entry,card,90) else card.addView(text(if (entry.kind == "TV ao Vivo") "▶" else "🎬", 29f, true, orange).apply { gravity = Gravity.CENTER })
                        card.addView(text(entry.name, 12f, true).apply { gravity = Gravity.CENTER; maxLines = 2 })
                        strip.addView(card, LinearLayout.LayoutParams(dp(130), dp(135)).apply { rightMargin = dp(9) })
                    }
                    highlights.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(strip) })
                }
            }
    }

    private fun settings() {
        if (!requireLicense()) return
        addingList=false
        begin("Configurações")
        root.addView(text("Adicionar sua fonte de conteúdo autorizada", 16f, false, muted))
        gap(14)

        button("ATUALIZAR LISTA") { xtreamLogin(true) }
        button("ADICIONAR OUTRA LISTA") { addAnotherList() }
        button("TROCAR DE LISTA") { switchSavedList() }
        button("SAIR DO LOGIN",Color.rgb(255,64,88)) { android.app.AlertDialog.Builder(this).setMessage("Desconectar e apagar os acessos salvos?").setNegativeButton("Cancelar",null).setPositiveButton("Sair") { _,_ -> forgetLogin(); catalogSession++; pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear(); items.clear(); apiBase=""; streamBase=""; streamCredentials=""; xtreamLogin() }.show() }
        gap(14)
        root.addView(text("Itens carregados: ${items.size}", 15f))
        gap(12)
        button("VOLTAR AO INÍCIO", panel) { home() }
    }

    private fun loginKey(): javax.crypto.SecretKey {
        val store = java.security.KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val alias = "iveplay_login_v1"
        (store.getKey(alias, null) as? javax.crypto.SecretKey)?.let { return it }
        val gen = javax.crypto.KeyGenerator.getInstance("AES", "AndroidKeyStore")
        gen.init(android.security.keystore.KeyGenParameterSpec.Builder(alias,
            android.security.keystore.KeyProperties.PURPOSE_ENCRYPT or android.security.keystore.KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE).build())
        return gen.generateKey()
    }

    private var addingList = false
    private var episodeQueue = emptyList<MediaEntry>()
    private var episodeStarter: ((MediaEntry) -> Unit)? = null

    private fun addAnotherList() {
        val prefs=getPreferences(MODE_PRIVATE)
        if(prefs.contains("second_login_data")) {
            android.app.AlertDialog.Builder(this).setMessage("Já existem duas listas salvas. Troque de lista para escolher qual deseja substituir.").setPositiveButton("OK",null).show()
            return
        }
        if(savedLogin()==null) { xtreamLogin(); return }
        addingList=true
        xtreamLogin()
    }

    private fun switchSavedList() {
        addingList=false
        val prefs=getPreferences(MODE_PRIVATE)
        val otherIv=prefs.getString("second_login_iv",null)
        val otherData=prefs.getString("second_login_data",null)
        val iv=prefs.getString("login_iv",null)
        val data=prefs.getString("login_data",null)
        if(otherIv==null || otherData==null || iv==null || data==null) {
            xtreamLogin()
            return
        }
        android.app.AlertDialog.Builder(this).setTitle("Trocar de lista").setItems(arrayOf("Usar outra lista salva","Substituir lista atual")) { _, which ->
            if(which==0) {
                if(prefs.edit().putString("login_iv",otherIv).putString("login_data",otherData).putString("second_login_iv",iv).putString("second_login_data",data).commit()) {
                    catalogSession++; pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear()
                    items.clear(); apiBase=""; streamBase=""; streamCredentials=""
                    restoreSession()
                } else toast("Não foi possível trocar de lista.")
            } else { xtreamLogin() }
        }.setNegativeButton("Cancelar",null).show()
    }

    private fun saveLogin(host: String, user: String, pass: String, delivery: Array<String>? = null) {
        val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(javax.crypto.Cipher.ENCRYPT_MODE, loginKey())
        val savedAccess = savedLogin()
        val same = savedAccess != null && savedAccess.optString(0) == host &&
            savedAccess.optString(1) == user && savedAccess.optString(2) == pass
        // Do not rewrite existing encrypted credentials on a successful reconnect.
        if (same && delivery == null && !addingList) return
        val record = JSONArray().put(host).put(user).put(pass)
        if (delivery != null && delivery[0] == host && delivery[1] == user && delivery[2] == pass) {
            record.put(delivery[3]).put(delivery[4].toLong())
        }
        val data = record.toString()
        val flags = android.util.Base64.NO_WRAP
        val prefs=getPreferences(MODE_PRIVATE)
        val editor=prefs.edit()
        if(addingList) {
            if(same) { addingList=false; toast("Esta lista já está cadastrada."); return }
            editor.putString("second_login_iv",prefs.getString("login_iv",null)).putString("second_login_data",prefs.getString("login_data",null))
        }
        check(editor.putString("login_iv", android.util.Base64.encodeToString(cipher.iv, flags))
            .putString("login_data", android.util.Base64.encodeToString(cipher.doFinal(data.toByteArray(Charsets.UTF_8)), flags)).commit())
        addingList=false
    }

    private fun forgetLogin() {
        addingList=false
        getPreferences(MODE_PRIVATE).edit().remove("login_iv").remove("login_data").remove("second_login_iv").remove("second_login_data").commit()
    }

    private fun savedLogin(): JSONArray? = try {
        val prefs = getPreferences(MODE_PRIVATE)
        val iv = prefs.getString("login_iv", null)
        val data = prefs.getString("login_data", null)
        if (iv == null || data == null) null else {
            val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(javax.crypto.Cipher.DECRYPT_MODE, loginKey(), javax.crypto.spec.GCMParameterSpec(128, android.util.Base64.decode(iv, android.util.Base64.NO_WRAP)))
            JSONArray(String(cipher.doFinal(android.util.Base64.decode(data, android.util.Base64.NO_WRAP)), Charsets.UTF_8))
        }
    } catch (_: Exception) { null }

    private fun sessionFile(host: String, credentials: String, kind: String): java.io.File {
        val key = java.security.MessageDigest.getInstance("SHA-256").digest((host + "\n" + credentials + "\n" + kind).toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it.toInt() and 255) }
        return java.io.File(filesDir, "session_catalog_" + key + ".bin")
    }

    private fun saveSessionCatalog(host: String, credentials: String, kind: String, entries: List<MediaEntry>) {
        if (entries.isEmpty()) return
        val atomic = android.util.AtomicFile(sessionFile(host,credentials,kind))
        var output: java.io.FileOutputStream? = null
        try {
            val buffer = java.io.ByteArrayOutputStream()
            java.util.zip.GZIPOutputStream(buffer).writer(Charsets.UTF_8).use { stream ->
                android.util.JsonWriter(stream).apply {
                    beginArray()
                    entries.forEach { e -> beginArray().value(e.name).value(e.url).value(e.group).value(e.kind).value(e.seriesId).value(e.streamId).value(e.artwork).value(e.description).endArray() }
                    endArray(); flush()
                }
            }
            val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(javax.crypto.Cipher.ENCRYPT_MODE, loginKey())
            val raw = atomic.startWrite()
            output = raw
            raw.write(cipher.iv.size); raw.write(cipher.iv); raw.write(cipher.doFinal(buffer.toByteArray()))
            atomic.finishWrite(raw)
        } catch (_: Exception) { output?.let { atomic.failWrite(it) } }
    }

    private fun loadSessionCatalog(host: String, credentials: String, kind: String): List<MediaEntry> {
        return try {
            val bytes = android.util.AtomicFile(sessionFile(host,credentials,kind)).readFully()
            val ivSize = bytes[0].toInt() and 255
            require(ivSize == 12 && bytes.size > ivSize + 1)
            val cipher = javax.crypto.Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(javax.crypto.Cipher.DECRYPT_MODE,loginKey(),javax.crypto.spec.GCMParameterSpec(128,bytes.copyOfRange(1,1+ivSize)))
            val plain = cipher.doFinal(bytes.copyOfRange(1+ivSize,bytes.size))
            val result = ArrayList<MediaEntry>()
            android.util.JsonReader(java.util.zip.GZIPInputStream(plain.inputStream()).reader(Charsets.UTF_8)).use { reader ->
                reader.beginArray()
                while(reader.hasNext()) {
                    reader.beginArray()
                    result.add(MediaEntry(reader.nextString(),reader.nextString(),reader.nextString(),reader.nextString(),reader.nextString(),reader.nextString(),reader.nextString(),reader.nextString()))
                    reader.endArray()
                }
                reader.endArray()
            }
            result
        } catch (_: Exception) { emptyList() }
    }

    private fun restoreSession() {
        if (!requireLicense()) return
        val sessionGeneration = licenseGeneration
        val saved = savedLogin()
        if(saved == null) { xtreamLogin(); return }
        val host = saved.optString(0)
        val m3u = saved.optString(1) == "__M3U__"
        val credentials = if(m3u) "__M3U__" else URLEncoder.encode(saved.optString(1),"UTF-8") + "/" + URLEncoder.encode(saved.optString(2),"UTF-8")
        begin("Início",false,true)
        root.addView(text("Abrindo catálogo salvo...",16f,true,orange))
        thread {
            val kinds = if(m3u) listOf("M3U") else listOf("TV ao Vivo","Filmes","Séries")
            val loaded = kinds.associateWith { kind ->
                val data = loadSessionCatalog(host,credentials,kind)
                if(data.isEmpty() && kind in listOf("Filmes","Séries")) readCatalogCache(catalogCacheFile(host,credentials,kind),kind,host,credentials) else data
            }
            runOnUiThread {
                if(isDestroyed || isFinishing || sessionGeneration != licenseGeneration || !requireLicense()) return@runOnUiThread
                if(loaded.values.all { it.isEmpty() }) { xtreamLogin(true,showEntry=false); return@runOnUiThread }
                catalogSession++
                items.clear(); loaded.values.forEach { items.addAll(it) }
                pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear()
                apiBase=""; streamBase=""; streamCredentials=""
                if(!m3u) {
                    streamBase=host; streamCredentials=credentials
                    apiBase="$host/player_api.php?username=${credentials.substringBefore('/')}&password=${credentials.substringAfter('/')}"
                    pendingKinds.addAll(kinds.filter { loaded[it].isNullOrEmpty() })
                }
                home()
                pendingKinds.toList().forEach { retryCatalog(it) }
            }
        }
    }

    private fun xtreamLogin(auto: Boolean = false, showEntry: Boolean = true, delivered: Array<String>? = null) {
        begin("Xtream Codes", false)
        root.addView(ImageView(this).apply { setImageResource(R.drawable.ive_logo); scaleType = ImageView.ScaleType.FIT_CENTER }, LinearLayout.LayoutParams(-1, dp(100)))
        root.addView(text("♛ IVEPLAY", 30f, true, orange).apply { gravity = Gravity.CENTER })
        root.addView(text("Seu entretenimento em um só lugar", 16f, false, muted).apply { gravity = Gravity.CENTER })
        gap(18)
        if (!licenseValid() || showEntry) {
            if (BuildConfig.LICENSE_PILOT_URL.isEmpty()) {
                root.addView(text("Servidor de ativação não configurado.",14f,false,muted))
                return
            }
            val entryRoot = root
            val controller = IveActivationController(this,
                licensingClient(), orange) { allowed, deadline ->
                licenseUntil = if (allowed) deadline else 0L
            }
            activationController = controller
            if (auto) controller.resumeSaved = resume@{ mac, serverTime ->
                val access = savedLogin() ?: return@resume
                val bound = access.length() > 3
                if (!IveStreamDelivery.reconnect(mac, serverTime,
                        if (bound) access.optString(3) else null,
                        if (bound) access.optLong(4, 0L) else null,
                        false, addingList)) return@resume
                entryRoot.post {
                    if (!isDestroyed && !isFinishing && root === entryRoot &&
                        activationController === controller && licenseValid() &&
                        savedLogin()?.toString() == access.toString()) {
                        licenseHandler.removeCallbacks(licenseWatch)
                        licenseHandler.postDelayed(licenseWatch, 1000L)
                        xtreamLogin(auto=true, showEntry=false)
                    }
                }
            }
            root.addView(controller.panel, LinearLayout.LayoutParams(-1,-2))
            controller.panel.addEntryAction("ADICIONAR LISTA") {
                if (!licenseValid()) toast("Ative o MAC antes de adicionar uma lista.")
                else {
                    licenseHandler.removeCallbacks(licenseWatch)
                    licenseHandler.postDelayed(licenseWatch,1000L)
                    if (auto && savedLogin()!=null && !addingList) restoreSession()
                    else xtreamLogin(auto=auto,showEntry=false)
                }
            }
            controller.onStreamReady({ savedLogin() != null }) { access, deadline, _ ->
                if (activationController === controller && deadline > android.os.SystemClock.elapsedRealtime()) {
                    licenseUntil = deadline
                    licenseHandler.removeCallbacks(licenseWatch)
                    licenseHandler.postDelayed(licenseWatch, 1000L)
                    xtreamLogin(showEntry=false, delivered=access)
                }
            }
            controller.refresh()
            return
        }
        val server = field("URL / Ex.: http://exemplo.com:8080")
        val user = field("Usuário")
        val pass = field("Senha", true)
        val showPassword = CheckBox(this).apply { text = "Mostrar senha"; setTextColor(Color.WHITE); buttonTintList = ColorStateList.valueOf(orange); setOnCheckedChangeListener { _, checked -> pass.transformationMethod = if (checked) null else android.text.method.PasswordTransformationMethod.getInstance(); pass.setSelection(pass.text.length) } }
        root.addView(showPassword)
        val saved = savedLogin()
        if(!addingList) saved?.let { server.setText(it.optString(0)); user.setText(it.optString(1)); pass.setText(it.optString(2)) }
        val status = text("Acesso por Xtream Codes", 14f, false, orange)
        root.addView(status)
        val progress = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 3; progress = 0; visibility = View.GONE; progressTintList = ColorStateList.valueOf(orange) }
        root.addView(progress, LinearLayout.LayoutParams(-1, dp(6)))
        gap(10)
        var loading = false
        button("ENTRAR") {
            if (loading || !requireLicense()) return@button
            val host = server.text.toString().trim().trimEnd('/')
            val username = user.text.toString().trim()
            val password = pass.text.toString().trim()
            if (!validUrl(host) || username.isBlank() || password.isBlank()) {
                toast("Preencha servidor, usuário e senha"); return@button
            }
            val u = URLEncoder.encode(username, "UTF-8")
            val p = URLEncoder.encode(password, "UTF-8")
            loading = true
            progress.isIndeterminate = true
            progress.visibility = View.VISIBLE
            status.text = "Conectando e carregando canais..."
            thread {
                try {
                    val api = "$host/player_api.php?username=$u&password=$p&action=get_live_streams"
                    val found = JSONArray(download(api, 12000, 20000, "IVEPlay/0.1"))
                    val channels = mutableListOf<MediaEntry>()
                    for (i in 0 until found.length()) {
                        val x = found.optJSONObject(i) ?: continue
                        val id = x.optString("stream_id")
                        if (id.isNotBlank()) channels.add(MediaEntry(x.optString("name","Canal"),"$host/live/$u/$p/$id.ts",x.optString("category_id","TV ao Vivo"),"TV ao Vivo",streamId = id, artwork = x.optString("stream_icon")))
                    }
                    val sorted = channels.sortedBy { livePriority(it.name) }
                    runOnUiThread {
                        loading = false
                        progress.visibility = View.GONE
                        if (!status.isAttachedToWindow || isFinishing || isDestroyed || !requireLicense()) return@runOnUiThread
                        if (sorted.isEmpty()) { status.text = "Nenhum canal disponível. Confira o acesso."; return@runOnUiThread }
                        try { saveLogin(host, username, password, delivered) } catch (_: Exception) { toast("Não foi possível salvar o acesso neste aparelho.") }
                        apiBase = "$host/player_api.php?username=$u&password=$p"
                        streamBase = host; streamCredentials = "$u/$p"
                        catalogSession++; pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear()
                        pendingKinds.addAll(listOf("Filmes","Séries"))
                        items.clear(); items.addAll(sorted)
                        thread { saveSessionCatalog(host,"$u/$p","TV ao Vivo",sorted) }
                        home()
                        retryCatalog("Filmes")
                        retryCatalog("Séries")
                        val session = catalogSession
                        thread {
                            try {
                                val categories = JSONArray(download("$host/player_api.php?username=$u&password=$p&action=get_live_categories",5000,7000))
                                val names = mutableMapOf<String,String>()
                                for (i in 0 until categories.length()) {
                                    val c = categories.optJSONObject(i) ?: continue
                                    names[c.optString("category_id")] = c.optString("category_name")
                                }
                                runOnUiThread {
                                    if (session != catalogSession || isDestroyed) return@runOnUiThread
                                    for (i in items.indices) if (items[i].kind == "TV ao Vivo") items[i] = items[i].copy(group = names[items[i].group]?.ifBlank { items[i].group } ?: items[i].group)
                                    val liveSnapshot = items.filter { it.kind == "TV ao Vivo" }
                                    thread { saveSessionCatalog(host,"$u/$p","TV ao Vivo",liveSnapshot) }
                                    invalidatePrepared("TV ao Vivo")
                                    if (currentPage == "Início" && player == null) home()
                                    else if (currentPage in listOf("TV ao Vivo", "Esportes", "Infantil") && player == null) splitCatalog(currentPage)
                                }
                            } catch (_: Exception) {}
                        }
                    }
                } catch (_: Exception) { runOnUiThread { loading = false; progress.visibility = View.GONE; status.text = "Falha na conexão ou resposta inválida. Tente novamente." } }
            }
        }
        val enter = root.getChildAt(root.childCount - 1)
        if (delivered != null && licenseValid()) {
            server.setText(delivered[0])
            user.setText(delivered[1])
            pass.setText(delivered[2])
            enter.post { if (enter.isAttachedToWindow && licenseValid()) enter.performClick() }
        }
        if (items.isNotEmpty()) button("VOLTAR", panel) { settings() }
        if (auto && saved != null) enter.post { if (enter.isAttachedToWindow) enter.performClick() }
    }

    private fun fetchCatalog(action: String, host: String, u: String, p: String, onBatch: ((List<MediaEntry>) -> Unit)? = null): List<MediaEntry> {
        val result = mutableListOf<MediaEntry>()
        var published = 0
        var lastPublish = 0L
        val categoryAction = when(action) { "get_live_streams" -> "get_live_categories"; "get_vod_streams" -> "get_vod_categories"; else -> "get_series_categories" }
        val categoryTask = java.util.concurrent.FutureTask {
            val groups = mutableMapOf<String, String>()
            try {
                val categories = JSONArray(download("$host/player_api.php?username=$u&password=$p&action=$categoryAction", 5000, 7000))
                for (i in 0 until categories.length()) {
                    val category = categories.optJSONObject(i) ?: continue
                    groups[category.optString("category_id")] = category.optString("category_name", "Outros")
                }
            } catch (_: Exception) {}
            groups
        }
        thread { categoryTask.run() }
        val connection = openCatalogConnection("$host/player_api.php?username=$u&password=$p&action=$action", 12000, 35000, "IVEPlay/0.1")
        val wantedFields = setOf("name","category_id","series_id","stream_id","container_extension","stream_icon","cover","plot")
        try {
            val input = connection.inputStream
            val groups = try { categoryTask.get(2, java.util.concurrent.TimeUnit.SECONDS) } catch (_: Exception) { emptyMap<String, String>() }
            val decoded = if (connection.contentEncoding.equals("gzip", true)) java.util.zip.GZIPInputStream(input) else input
            android.util.JsonReader(decoded.reader(Charsets.UTF_8)).use { reader ->
                reader.beginArray()
                while (reader.hasNext()) {
                    if (reader.peek() != android.util.JsonToken.BEGIN_OBJECT) { reader.skipValue(); continue }
                    val obj = org.json.JSONObject()
                    reader.beginObject()
                    while (reader.hasNext()) {
                        val key = reader.nextName()
                        if (key in wantedFields && (reader.peek() == android.util.JsonToken.STRING || reader.peek() == android.util.JsonToken.NUMBER)) obj.put(key,reader.nextString()) else reader.skipValue()
                    }
                    reader.endObject()
                                val name = obj.optString("name", "Conteúdo")
                                val group = groups[obj.optString("category_id")] ?: obj.optString("category_id", "Outros")
                                val id = if (action == "get_series") obj.optString("series_id") else obj.optString("stream_id")
                                if (id.isBlank()) continue
                                when (action) {
                                    "get_live_streams" -> result.add(MediaEntry(name, "$host/live/$u/$p/$id.ts", group, "TV ao Vivo", streamId = id, artwork = obj.optString("stream_icon")))
                                    "get_vod_streams" -> {
                                        val ext = obj.optString("container_extension", "mp4").ifBlank { "mp4" }
                                        result.add(MediaEntry(name, "$host/movie/$u/$p/$id.$ext", group, "Filmes", artwork = obj.optString("stream_icon"), description = obj.optString("plot")))
                                    }
                                    // Series require selecting a season/episode; don't invent a playback URL.
                                    "get_series" -> result.add(MediaEntry(name, "", group, "Séries", id, artwork = obj.optString("cover"), description = obj.optString("plot")))
                                }
                    if (onBatch != null && result.size - published >= (if (published == 0) 60 else 500) && (published == 0 || android.os.SystemClock.elapsedRealtime() - lastPublish >= 1500L)) {
                        onBatch(result.subList(published,result.size).toList())
                        published = result.size
                        lastPublish = android.os.SystemClock.elapsedRealtime()
                    }
                }
                reader.endArray()
            }
        } finally { connection.disconnect() }
        return result
    }

    private fun boundedCatalog(action: String, host: String, u: String, p: String, seconds: Long, onBatch: ((List<MediaEntry>) -> Unit)? = null): List<MediaEntry> {
        val executor = java.util.concurrent.Executors.newSingleThreadExecutor()
        val future = executor.submit(java.util.concurrent.Callable { fetchCatalog(action, host, u, p, onBatch) })
        return try { future.get(seconds, java.util.concurrent.TimeUnit.SECONDS) }
        finally { future.cancel(true); executor.shutdownNow() }
    }

    private val pendingKinds = mutableSetOf<String>()
    private val retryingKinds = mutableSetOf<String>()
    private var catalogSession = 0
    private data class PreparedCatalog(val entries: List<MediaEntry>, val index: List<Triple<MediaEntry,String,String>>, val groups: List<String>)
    private val preparedCatalogs = mutableMapOf<String,PreparedCatalog>()
    private val catalogRevisions = mutableMapOf<String,Int>()
    private fun invalidatePrepared(kind: String) {
        preparedCatalogs.remove(kind)
        catalogRevisions[kind] = (catalogRevisions[kind] ?: 0) + 1
    }
    private fun prepareCatalog(entries: List<MediaEntry>): PreparedCatalog {
        val live = entries.isNotEmpty() && entries.all { it.kind == "TV ao Vivo" }
        val grouped = entries.map { entry -> if(entry.kind == "TV ao Vivo" && isRedeTv(entry.name)) entry.copy(group = "REDETV!") else entry }
        val sorted = grouped.distinctBy { if (it.url.isNotBlank()) it.url else it.kind + ":" + it.seriesId }.map { (if(live) livePriority(it.name) else vodSortKey(it)) to it }.sortedBy { it.first }.map { it.second }
        return PreparedCatalog(sorted, sorted.map { Triple(it, normalizedName(it.name), normalizedName(it.group)) }, sorted.map { it.group }.distinct().sortedBy { if(live) liveGroupPriority(it) else vodGroupSortKey(it) })
    }

    private fun catalogCacheFile(host: String, credentials: String, kind: String): java.io.File {
        val key = java.security.MessageDigest.getInstance("SHA-256").digest((host + "\n" + credentials + "\n" + kind).toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it.toInt() and 255) }
        return java.io.File(cacheDir, "catalog_v1_" + key + ".gz")
    }

    private fun readCatalogCache(file: java.io.File, kind: String, host: String, credentials: String): List<MediaEntry> {
        if (!file.isFile || System.currentTimeMillis() - file.lastModified() > 7L * 24 * 60 * 60 * 1000) return emptyList()
        return try {
            val result = ArrayList<MediaEntry>()
            android.util.JsonReader(java.util.zip.GZIPInputStream(file.inputStream()).reader(Charsets.UTF_8)).use { reader ->
                reader.beginArray()
                while (reader.hasNext()) {
                    reader.beginArray()
                    val name = reader.nextString()
                    val group = reader.nextString()
                    val id = reader.nextString()
                    val extension = reader.nextString()
                    val art = reader.nextString()
                    val description = reader.nextString()
                    reader.endArray()
                    val url = if (kind == "Filmes") "$host/movie/$credentials/$id.$extension" else ""
                    result.add(MediaEntry(name,url,group,kind,seriesId = if (kind == "Séries") id else "",artwork = art,description = description))
                }
                reader.endArray()
            }
            result
        } catch (_: Exception) { emptyList() }
    }

    private fun writeCatalogCache(file: java.io.File, kind: String, entries: List<MediaEntry>) {
        if (entries.isEmpty()) return
        val atomic = android.util.AtomicFile(file)
        var output: java.io.FileOutputStream? = null
        try {
            val raw = atomic.startWrite()
            output = raw
            val gzip = java.util.zip.GZIPOutputStream(raw)
            val writer = android.util.JsonWriter(gzip.writer(Charsets.UTF_8))
            writer.beginArray()
            entries.forEach { entry ->
                val tail = entry.url.substringAfterLast('/')
                val id = if (kind == "Séries") entry.seriesId else tail.substringBeforeLast('.')
                val ext = if (kind == "Filmes") tail.substringAfterLast('.', "mp4") else ""
                writer.beginArray().value(entry.name).value(entry.group).value(id).value(ext).value(entry.artwork).value(entry.description).endArray()
            }
            writer.endArray()
            writer.flush()
            gzip.finish()
            atomic.finishWrite(raw)
        } catch (_: Exception) { output?.let { atomic.failWrite(it) } }
    }

    private fun retryCatalog(kind: String) {
        if (streamBase.isBlank() || !retryingKinds.add(kind)) return
        val host = streamBase
        val credentials = streamCredentials
        val session = catalogSession
        val action = when(kind) { "TV ao Vivo" -> "get_live_streams"; "Filmes" -> "get_vod_streams"; else -> "get_series" }
        thread {
            try {
                val cache = catalogCacheFile(host,credentials,kind)
                val cached = if (kind != "TV ao Vivo") readCatalogCache(cache,kind,host,credentials) else emptyList()
                val cachedPrepared = if (cached.isNotEmpty()) prepareCatalog(cached) else null
                if (cachedPrepared != null) runOnUiThread {
                    if (catalogSession == session && !isFinishing && !isDestroyed) {
                        items.removeAll { it.kind == kind }
                        items.addAll(cached)
                        invalidatePrepared(kind)
                        preparedCatalogs[kind] = cachedPrepared
                        pendingKinds.remove(kind)
                        if (currentPage == kind && player == null) splitCatalog(kind)
                    }
                }
                var firstBatch = true
                val result = boundedCatalog(action, host, credentials.substringBefore('/'), credentials.substringAfter('/'), 60L) { batch ->
                    if (kind != "TV ao Vivo" && cached.isEmpty()) {
                        val initial = firstBatch
                        firstBatch = false
                        runOnUiThread {
                            if (catalogSession != session || isFinishing || isDestroyed || kind !in retryingKinds) return@runOnUiThread
                            if (initial) items.removeAll { it.kind == kind }
                            items.addAll(batch)
                            if (initial) {
                                invalidatePrepared(kind)
                                pendingKinds.remove(kind)
                                if (currentPage == kind) splitCatalog(kind)
                            }
                        }
                    }
                }
                val sorted = result.map { (if(kind == "TV ao Vivo") livePriority(it.name) else vodSortKey(it)) to it }.sortedBy { it.first }.map { it.second }
                val updatedPrepared = if (kind != "TV ao Vivo" && sorted.isNotEmpty()) prepareCatalog(sorted) else null
                if (kind != "TV ao Vivo" && sorted.isNotEmpty()) writeCatalogCache(cache,kind,sorted)
                if (sorted.isNotEmpty()) saveSessionCatalog(host,credentials,kind,sorted)
                runOnUiThread {
                    if (catalogSession != session || isFinishing || isDestroyed) return@runOnUiThread
                    retryingKinds.remove(kind)
                    pendingKinds.remove(kind)
                    if (sorted.isNotEmpty() || cached.isEmpty()) {
                        items.removeAll { it.kind == kind }
                        items.addAll(sorted)
                        invalidatePrepared(kind)
                        if (updatedPrepared != null) preparedCatalogs[kind] = updatedPrepared
                    }
                    if (player == null && (currentPage == kind || (kind == "TV ao Vivo" && currentPage in listOf("Esportes", "Infantil")))) splitCatalog(currentPage)
                    else if (currentPage == "Início" && player == null) refreshHomeHighlights()
                    toast("${sorted.size} itens de $kind carregados")
                }
            } catch (_: Exception) {
                runOnUiThread {
                    if (catalogSession != session || isFinishing || isDestroyed) return@runOnUiThread
                    retryingKinds.remove(kind)
                    if (items.none { it.kind == kind }) pendingKinds.add(kind)
                    toast("$kind: atualização incompleta.")
                    if (player == null && (currentPage == kind || (kind == "TV ao Vivo" && currentPage in listOf("Esportes", "Infantil")))) splitCatalog(currentPage)
                }
            }
        }
    }

    private fun validUrl(value: String) = value.startsWith("https://", true) || value.startsWith("http://", true)

    private class RedirectFailure(message: String): java.io.IOException(message)

    private fun openCatalogConnection(link: String, connectMs: Int, readMs: Int, agent: String): HttpURLConnection {
        check(licenseValid()) { "Activation required" }
        var current = URL(link)
        val visited = mutableSetOf<String>()
        repeat(6) {
            if (!visited.add(current.toExternalForm())) throw RedirectFailure("Redirecionamento circular.")
            val connection = (current.openConnection() as HttpURLConnection).apply {
                connectTimeout = connectMs
                readTimeout = readMs
                instanceFollowRedirects = false
                setRequestProperty("User-Agent", agent)
                setRequestProperty("Accept-Encoding", "gzip")
            }
            var keep = false
            try {
                val code = connection.responseCode
                if (code in listOf(301,302,303,307,308)) {
                    val location = connection.getHeaderField("Location") ?: throw RedirectFailure("HTTP $code sem destino.")
                    val next = try { URL(current, location) } catch (_: Exception) { throw RedirectFailure("HTTP $code com destino inválido.") }
                    if (next.protocol !in listOf("http","https") || next.userInfo != null || !next.host.equals(current.host,true))
                        throw RedirectFailure("HTTP $code: destino externo ou inválido.")
                    if (current.protocol == "https" && next.protocol != "https")
                        throw RedirectFailure("HTTP $code: retorno inseguro para HTTP bloqueado.")
                    current = next
                } else {
                    if (code !in 200..299) throw java.io.IOException("HTTP " + code)
                    keep = true
                    return connection
                }
            } finally { if (!keep) connection.disconnect() }
        }
        throw RedirectFailure("Limite de redirecionamentos atingido.")
    }

    private fun download(link: String, connectMs: Int = 12000, readMs: Int = 20000, agent: String = "IVEPLAY/2.0"): String {
        val connection = openCatalogConnection(link, connectMs, readMs, agent)
        return try {
            val input = connection.inputStream
            val decoded = if (connection.contentEncoding.equals("gzip", true)) java.util.zip.GZIPInputStream(input) else input
            decoded.bufferedReader().use { it.readText() }
        } finally { connection.disconnect() }
    }

    private val priorityChannels = listOf("sbt","globo","band","rede tv","record","hbo","space","telecine","discovery","national geographic","sony","warner","tnt","espn","sportv","premiere","cultura")
    private val priorityPattern = priorityChannels.map { Regex("(^|[^a-z0-9])" + Regex.escape(it) + "([^a-z0-9]|$)") }
    private val redeTvPattern = Regex("""(^|[^a-z0-9])rede[\s._-]*tv([^a-z0-9]|$)""")
    private fun isRedeTv(name: String): Boolean = redeTvPattern.containsMatchIn(normalizedName(name))
    private fun liveGroupPriority(name: String): String {
        val clean = normalizedName(name).trim()
        if(clean == "band" || clean == "bandeirantes" || clean == "bande") return "02" + channelSortKey(name)
        if(isRedeTv(name)) return "03" + channelSortKey(name)
        if(priorityPattern[2].containsMatchIn(clean)) return "04a" + channelSortKey(name)
        return livePriority(name)
    }

    private fun livePriority(name: String): String {
        val clean = normalizedName(name).replace(Regex("""\brede[\s._-]*tv\b"""),"rede tv").replace(Regex("""\b(bandeirantes|bande)\b"""),"band")
        if (Regex("""\bsbt[\s._-]*news\b""").containsMatchIn(clean)) return "zz" + channelSortKey(name)
        val rank = priorityPattern.indexOfFirst { it.containsMatchIn(clean) }
        return (if(rank < 0) "99" else rank.toString().padStart(2,'0')) + channelSortKey(name)
    }

    private val adultLabelPattern = Regex("""(^|[^a-z0-9])(adulto[s]?|adult|xxx|18\+|porn[oô]?|er[oó]tic[oa]s?)([^a-z0-9]|$)""")
    private fun restricted(entry: MediaEntry): Boolean {
        val label = (entry.group + " " + entry.name).lowercase(java.util.Locale.ROOT)
        return adultLabelPattern.containsMatchIn(label)
    }

    private fun vodGroupSortKey(name: String): String =
        (if (adultLabelPattern.containsMatchIn(normalizedName(name))) "1" else "0") + channelSortKey(name)

    private fun vodSortKey(entry: MediaEntry): String =
        (if (restricted(entry)) "1" else "0") + channelSortKey(entry.name)

    private fun channelSortKey(name: String): String {
        // Ignore decorative prefixes, spaces and invisible formatting before classifying.
        val clean = normalizedName(name).replace(Regex("^[^\\p{L}\\p{N}]+"), "")
        val first = clean.firstOrNull()
        val bucket = when {
            first?.isLetter() == true -> "0"
            first?.isDigit() == true -> "2"
            else -> "1"
        }
        return bucket + clean
    }

    private fun normalizedName(clean: String): String = java.text.Normalizer.normalize(clean, java.text.Normalizer.Form.NFD)
            .replace(Regex("\\p{M}+"), "").lowercase(java.util.Locale.ROOT)

    private fun filtered(page: String): List<MediaEntry> = when (page) {
        "Início", "Buscar" -> items
        "Favoritos" -> items.filter { it.url.isNotBlank() && it.url in favorites }
        "Histórico" -> history.mapNotNull { key -> items.find { it.url == key && key.isNotBlank() } }
        "Esportes" -> items.filter { it.kind == "TV ao Vivo" && listOf("sport", "esport", "futebol", "football", "espn", "premiere", "combate", "ufc", "dazn").any { word -> word in it.group.lowercase() || word in it.name.lowercase() } }
        "Infantil" -> items.filter { it.kind == "TV ao Vivo" && listOf("infantil", "kids", "desenho", "cartoon", "disney", "nickelodeon", "nick jr", "gloob", " discovery kids", "baby tv", "boomerang").any { word -> word in it.group.lowercase() || word in it.name.lowercase() } }
        else -> items.filter { it.kind == page }
    }

    private val artCache = object : android.util.LruCache<String, android.graphics.Bitmap>(24 * 1024 * 1024) { override fun sizeOf(key: String, value: android.graphics.Bitmap): Int = value.byteCount }
    private val artExecutor = java.util.concurrent.ThreadPoolExecutor(2,2,0L,java.util.concurrent.TimeUnit.MILLISECONDS,java.util.concurrent.ArrayBlockingQueue<Runnable>(96),java.util.concurrent.ThreadPoolExecutor.DiscardOldestPolicy())

    private fun artwork(entry: MediaEntry, parent: LinearLayout, height: Int = 120) {
        if (!validUrl(entry.artwork)) return
        val url = entry.artwork
        val view = ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            contentDescription = "Capa: " + entry.name
            setBackgroundColor(panel)
        }
        parent.addView(view, LinearLayout.LayoutParams(-1,dp(height)))
        artCache.get(url)?.let { view.setImageBitmap(it); return }
        artExecutor.execute {
            try {
                val connection = URL(url).openConnection() as HttpURLConnection
                connection.connectTimeout = 5000
                connection.readTimeout = 7000
                val bitmap = try {
                    connection.inputStream.use { input ->
                        val data = java.io.ByteArrayOutputStream()
                        val buffer = ByteArray(8192)
                        var total = 0
                        while (true) {
                            val n = input.read(buffer)
                            if (n < 0) break
                            total += n
                            if (total > 4 * 1024 * 1024) throw java.io.IOException("Imagem muito grande")
                            data.write(buffer,0,n)
                        }
                        val bytes = data.toByteArray()
                        val opts = android.graphics.BitmapFactory.Options().apply { inJustDecodeBounds = true }
                        android.graphics.BitmapFactory.decodeByteArray(bytes,0,bytes.size,opts)
                        var sample = 1
                        while (opts.outWidth / sample > 600 || opts.outHeight / sample > 800) sample *= 2
                        opts.inJustDecodeBounds = false
                        opts.inSampleSize = sample
                        android.graphics.BitmapFactory.decodeByteArray(bytes,0,bytes.size,opts)
                    }
                } finally { connection.disconnect() }
                if (bitmap != null) {
                    artCache.put(url,bitmap)
                    runOnUiThread { if (view.isAttachedToWindow && !isDestroyed) view.setImageBitmap(bitmap) }
                }
            } catch (_: Exception) {}
        }
    }

    private fun splitCatalog(page: String) {
        if (!requireLicense()) return
        begin(page, fixedPanel = true)
        root.setPadding(dp(16), dp(6), dp(16), dp(8))
        val kind = if (page in listOf("Esportes", "Infantil")) "TV ao Vivo" else page
        val waiting = kind in pendingKinds && items.none { it.kind == kind }
        if (waiting) {
            root.addView(text(if (kind in retryingKinds) "Carregando $kind..." else "Selecione carregar para acessar $kind.", 16f, true, orange))
            val busy = kind in retryingKinds
            if (busy) root.addView(ProgressBar(this).apply { indeterminateTintList = ColorStateList.valueOf(orange) })
            else button("CARREGAR " + kind.uppercase(java.util.Locale.ROOT)) { retryCatalog(kind); splitCatalog(page) }
        }
        val search = field("Buscar por nome ou categoria")
        val searchRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        root.removeView(search)
        searchRow.addView(text(page, 18f, true), LinearLayout.LayoutParams(0, dp(34), 1f))
        search.textSize = 12f
        search.setPadding(dp(10), 0, dp(10), 0)
        search.minHeight = 0
        searchRow.addView(search, LinearLayout.LayoutParams(0, dp(32), 1.6f))
        searchRow.addView(settingsShortcut(),LinearLayout.LayoutParams(dp(90),dp(36)).apply { leftMargin=dp(4) })
        root.addView(searchRow, LinearLayout.LayoutParams(-1, dp(40)).apply { bottomMargin = dp(4) })
        val columns = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        root.addView(columns, LinearLayout.LayoutParams(-1, 0, 1f))
        fun pane(weight: Float): LinearLayout {
            val content = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(5),dp(5),dp(5),dp(5)) }
            val scroll = ScrollView(this).apply {
                addView(content, android.widget.FrameLayout.LayoutParams(-1, -2))
                isFillViewport = true
                isVerticalScrollBarEnabled = true
                isScrollbarFadingEnabled = false
                overScrollMode = View.OVER_SCROLL_IF_CONTENT_SCROLLS
            }
            columns.addView(scroll, LinearLayout.LayoutParams(0,-1,weight))
            return content
        }
        val navigation = pane(0.62f)
        listOf("Canais" to "TV ao Vivo", "Filmes" to "Filmes", "Séries" to "Séries", "Esportes" to "Esportes", "Infantil" to "Infantil").forEach { (label, destination) ->
            navigation.addView(text(label,11f,true,if(page == destination) Color.BLACK else Color.WHITE).apply {
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(4),dp(9),dp(2),dp(9))
                background = shape(if(page == destination) orange else panel,8,orange)
                isFocusable = true
                setOnClickListener { if(page != destination) splitCatalog(destination) }
            },LinearLayout.LayoutParams(-1,-2).apply { bottomMargin = dp(6) })
        }
        val groups = pane(1.2f)
        val titles = pane(1.7f)
        val preview = pane(2.4f)
        var source = emptyList<MediaEntry>()
        var indexed = emptyList<Triple<MediaEntry,String,String>>()
        var groupNames = emptyList<String>()
        val screenRoot = root
        var filterVersion = 0
        var selected: String? = null
        var request = 0
        var limit = 40
        var renderedCount = 0
        fun cell(parent: LinearLayout, label: String, active: Boolean = false, action: () -> Unit) {
            parent.addView(text(label,14f,true).apply {
                setPadding(dp(10),dp(9),dp(10),dp(9))
                background = android.graphics.drawable.StateListDrawable().apply { addState(intArrayOf(android.R.attr.state_focused), shape(Color.rgb(165, 65, 12),8,Color.WHITE)); addState(intArrayOf(),shape(if(active) orange else panel,8,orange)) }
                isFocusable = true
                setOnClickListener { action() }
            }, LinearLayout.LayoutParams(-1,-2).apply { bottomMargin = dp(6) })
        }
        fun start(entry: MediaEntry) {
            player?.release(); player = null
            preview.removeAllViews()
            preview.addView(text(entry.name,18f,true,orange))
            val view = PlayerView(this).apply { useController = true; controllerShowTimeoutMs = 4000 }
            preview.addView(view, LinearLayout.LayoutParams(-1,dp(180)))
            view.post { if (view.isAttachedToWindow && view.width > 0) { view.layoutParams = view.layoutParams.apply { this.height = view.width * 9 / 16 } } }
            try {
                player = compatiblePlayer(view, entry)
                previewEntryUrl = entry.url
                history.remove(entry.url); history.add(0,entry.url)
                while(history.size > 100) history.removeAt(history.lastIndex)
                getPreferences(MODE_PRIVATE).edit().putString("history",history.joinToString("\n")).apply()
            } catch (_: Exception) { toast("Não foi possível reproduzir") }
            if (entry.description.isNotBlank()) preview.addView(text(entry.description,13f,false,muted))
            cell(preview,"⛶ TELA CHEIA") { play(entry) }
            cell(preview,if(entry.url in favorites) "★ Remover favorito" else "☆ Favoritar") {
                if (!favorites.add(entry.url)) favorites.remove(entry.url)
                getPreferences(MODE_PRIVATE).edit().putStringSet("favorites",favorites.toSet()).apply()
                toast("Favoritos atualizados")
            }
        }
        fun choose(entry: MediaEntry) {
            episodeQueue=emptyList(); episodeStarter=null
            val token = ++request
            if (entry.url.isNotBlank()) { start(entry); return }
            player?.release(); player = null
            preview.removeAllViews()
            preview.addView(text("Carregando temporadas...",16f,true,orange))
            val api = apiBase
            val host = streamBase
            val credentials = streamCredentials
            thread {
                try {
                    val id = URLEncoder.encode(entry.seriesId, "UTF-8")
                    val json = org.json.JSONObject(download("$api&action=get_series_info&series_id=$id"))
                    val episodes = json.optJSONObject("episodes") ?: org.json.JSONObject()
                    val seasons = episodes.keys().asSequence().toList().sortedWith(compareBy<String> { it.toIntOrNull() ?: Int.MAX_VALUE }.thenBy { it })
                    runOnUiThread {
                        if (token != request || !preview.isAttachedToWindow) return@runOnUiThread
                        preview.removeAllViews()
                        preview.addView(text(entry.name,18f,true,orange))
                        artwork(entry,preview,110)
                        if (entry.description.isNotBlank()) preview.addView(text(entry.description,13f,false,muted))
                        if (seasons.isEmpty()) preview.addView(text("Nenhum episódio disponível."))
                        seasons.forEach { season ->
                            cell(preview,"Temporada $season") {
                                preview.removeAllViews()
                                cell(preview,"← Temporadas") { choose(entry) }
                                fun seasonEntries(number: String): List<MediaEntry> {
                                    val list=episodes.optJSONArray(number) ?: JSONArray()
                                    return (0 until list.length()).mapNotNull { i ->
                                        val ep=list.optJSONObject(i) ?: return@mapNotNull null
                                        val eid=ep.optString("id")
                                        if(eid.isBlank()) return@mapNotNull null
                                        val ext=ep.optString("container_extension","mp4").ifBlank { "mp4" }
                                        MediaEntry(ep.optString("title","Episódio ${i+1}"),"$host/series/$credentials/$eid.$ext",entry.group,"Séries")
                                    }
                                }
                                val queue=seasons.flatMap { seasonEntries(it) }
                                seasonEntries(season).forEach { episode ->
                                    cell(preview,episode.name) {
                                        episodeQueue=queue
                                        episodeStarter={ selected -> start(selected) }
                                        start(episode)
                                    }
                                }
                            }
                        }
                    }
                } catch (_: Exception) { runOnUiThread { if(token == request && preview.isAttachedToWindow) { preview.removeAllViews(); preview.addView(text("Falha ao carregar episódios.")); cell(preview,"Tentar novamente") { choose(entry) } } } }
            }
        }
        fun renderTitles(append: Boolean = false) {
            val version = ++filterVersion
            val q = normalizedName(search.text.toString().trim())
            val group = selected
            val visibleLimit = limit
            fun showResults(results: List<MediaEntry>) {
            if (root !== screenRoot || version != filterVersion || isDestroyed) return
            if (!append) { titles.removeAllViews(); renderedCount = 0; (titles.parent as? ScrollView)?.scrollTo(0,0) }
            else if (titles.childCount > 0) titles.removeViewAt(titles.childCount - 1)

            if (!append) titles.addView(text(if (page in listOf("TV ao Vivo", "Esportes", "Infantil")) "Canais (${results.size})" else "Títulos (${results.size})",16f,true,orange))
            results.drop(renderedCount).take(visibleLimit - renderedCount).forEach { entry ->
                val banner = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    setPadding(dp(7),dp(6),dp(7),dp(6))
                    background = android.graphics.drawable.StateListDrawable().apply {
                        addState(intArrayOf(android.R.attr.state_focused),shape(Color.rgb(92,38,15),10,orange))
                        addState(intArrayOf(),shape(panel,10,Color.rgb(80,48,32)))
                    }
                    isFocusable = true
                    setOnClickListener { choose(entry) }
                }
                if (validUrl(entry.artwork)) artwork(entry,banner,52)
                banner.addView(text(entry.name,13f,true).apply { maxLines = 2; setPadding(0,dp(4),0,dp(4)) })
                titles.addView(banner,LinearLayout.LayoutParams(-1,-2).apply { bottomMargin = dp(6) })
            }
            renderedCount = minOf(visibleLimit, results.size)
            if(results.size > visibleLimit) cell(titles,"Mostrar mais") { limit += 40; renderTitles(true) }
            }
            if (group == null && q.isBlank()) showResults(source)
            else if (page == "Filmes" || page == "Séries") {
                val snapshot = indexed
                thread {
                    val results = snapshot.asSequence().filter { (group == null || it.first.group == group) && (it.second.contains(q) || it.third.contains(q)) }.map { it.first }.toList()
                    runOnUiThread { showResults(results) }
                }
            } else showResults(indexed.asSequence().filter { (group == null || it.first.group == group) && (it.second.contains(q) || it.third.contains(q)) }.map { it.first }.toList())
        }
        fun renderGroups() {
            groups.removeAllViews()
            groups.addView(text("Categorias",16f,true,orange))
            cell(groups,"Todos",selected == null) { selected = null; limit = 40; renderGroups(); renderTitles() }
            groupNames.forEach { group ->
                val label = if (group.isNotBlank() && group.all(Char::isDigit)) "Categoria $group" else group.ifBlank { "Outros" }
                cell(groups,label,selected == group) { selected = group; limit = 40; renderGroups(); renderTitles() }
            }
        }
        preview.addView(text("Selecione um título para assistir",16f,true,muted))
        search.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) { limit = 40; renderTitles() }
            override fun afterTextChanged(s: Editable?) {}
        })
        if (waiting) return
        val isVod = page == "Filmes" || page == "Séries"
        val revision = catalogRevisions[page] ?: 0
        val session = catalogSession
        fun applyPrepared(data: PreparedCatalog) {
            if (root !== screenRoot || isDestroyed) return
            source = data.entries; indexed = data.index; groupNames = data.groups
            renderGroups(); renderTitles()
        }
        val existing = if (isVod) preparedCatalogs[page] else null
        if (existing != null) {
            applyPrepared(existing)
        } else {
            val entries = filtered(page)
            if (isVod) {
                titles.addView(text("Carregando...",16f,true,orange))
                thread {
                    val prepared = prepareCatalog(entries)
                    runOnUiThread {
                        if (catalogSession != session || isDestroyed || (catalogRevisions[page] ?: 0) != revision) return@runOnUiThread
                        preparedCatalogs[page] = prepared
                        applyPrepared(prepared)
                    }
                }
            } else applyPrepared(prepareCatalog(entries))
        }
    }

    private fun catalog(page: String) {
        if (!requireLicense()) return
        if (page in listOf("TV ao Vivo", "Filmes", "Séries", "Esportes", "Infantil")) { splitCatalog(page); return }
        begin(page)
        val search = field("Buscar por nome ou categoria")
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(list)
        fun render(query: String) {
            list.removeAllViews()
            val results = filtered(page).filter { it.name.contains(query, true) || it.group.contains(query, true) }
            if (results.isEmpty()) {
                list.addView(text(if (items.isEmpty()) "Conecte seu servidor em Configurações." else "Nenhum item encontrado.", 15f, false, muted))
            }
            results.take(250).forEach { entry ->
                val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL; background = shape(panel) }
                val info = text("▶  ${entry.name}\n     ${entry.group}", 14f, true).apply {
                    setPadding(dp(12), dp(9), dp(4), dp(9))
                    maxLines = 3
                    setOnClickListener { play(entry) }
                }
                row.addView(info, LinearLayout.LayoutParams(0, dp(72), 1f))
                val fav = text(if (entry.url in favorites && entry.url.isNotBlank()) "★" else "☆", 26f, true, orange).apply {
                    gravity = Gravity.CENTER
                    setOnClickListener {
                        if (entry.url.isBlank()) { toast("Selecione um episódio para favoritar"); return@setOnClickListener }
                        if (!favorites.add(entry.url)) favorites.remove(entry.url)
                        getPreferences(MODE_PRIVATE).edit().putStringSet("favorites", favorites.toSet()).apply()
                        render(query)
                    }
                }
                row.addView(fav, LinearLayout.LayoutParams(dp(48), dp(72)))
                list.addView(row, LinearLayout.LayoutParams(-1, dp(72)).apply { bottomMargin = dp(9) })
            }
            if (results.size > 250) list.addView(text("Mostrando 250 resultados. Refine sua busca.", 13f, false, muted))
        }
        search.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) { render(s.toString()) }
            override fun afterTextChanged(s: Editable?) {}
        })
        render("")
    }

    @androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)
    private fun compatiblePlayer(view: PlayerView, entry: MediaEntry): ExoPlayer {
        check(licenseValid()) { "Activation required" }
        val http = androidx.media3.datasource.DefaultHttpDataSource.Factory()
            .setUserAgent("IVEPLAY/2.0")
            .setAllowCrossProtocolRedirects(true)
            .setConnectTimeoutMs(15000)
            .setReadTimeoutMs(30000)
        val source = androidx.media3.exoplayer.source.DefaultMediaSourceFactory(this)
            .setDataSourceFactory(androidx.media3.datasource.DefaultDataSource.Factory(this, http))
        val engine = ExoPlayer.Builder(this).setMediaSourceFactory(source).build()
        view.player = engine
        val handler = android.os.Handler(android.os.Looper.getMainLooper())
        var firstFrame = false
        var failed = false
        var warned = false
        val checkVideo = Runnable {
            if (player === engine && view.isAttachedToWindow && engine.playWhenReady && !firstFrame && !failed && !warned) {
                warned = true
                val detail = when (engine.playbackState) {
                    androidx.media3.common.Player.STATE_BUFFERING -> "Canal ainda carregando: verifique a conexão ou a disponibilidade da transmissão."
                    androidx.media3.common.Player.STATE_READY -> "Transmissão conectada, mas sem imagem de vídeo. Confira a fonte ou teste outro player."
                    else -> "Transmissão ainda não iniciou. Confira a disponibilidade do canal."
                }
                toast(detail)
            }
        }
        engine.addListener(object : androidx.media3.common.Player.Listener {
            override fun onRenderedFirstFrame() {
                firstFrame = true
                handler.removeCallbacks(checkVideo)
            }
            override fun onPlayerError(error: androidx.media3.common.PlaybackException) {
                failed = true
                handler.removeCallbacks(checkVideo)
                if (player !== engine || !view.isAttachedToWindow) return
                val response = generateSequence<Throwable>(error) { it.cause }.filterIsInstance<androidx.media3.datasource.HttpDataSource.InvalidResponseCodeException>().firstOrNull()
                val detail = when (response?.responseCode) {
                    401, 403 -> "Acesso recusado pelo servidor. Confira as permissões da conta."
                    302 -> "Redirecionamento de reprodução não concluído pelo servidor."
                    404 -> "Endereço de reprodução indisponível."
                    429 -> "Limite de conexões do servidor atingido."
                    null -> "Falha de reprodução: " + error.errorCodeName
                    else -> "Erro HTTP " + response.responseCode
                }
                toast(detail)
            }
        })
        engine.setMediaItem(MediaItem.fromUri(entry.url))
        engine.prepare()
        engine.playWhenReady = true
        handler.postDelayed(checkVideo, 20000L)
        return engine
    }

    private var fullScreenPlayback = false

    @Suppress("DEPRECATION")
    private fun immersivePlayback(enabled: Boolean) {
        if (enabled) {
            window.addFlags(android.view.WindowManager.LayoutParams.FLAG_FULLSCREEN)
            window.decorView.systemUiVisibility = (View.SYSTEM_UI_FLAG_FULLSCREEN
                or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                or View.SYSTEM_UI_FLAG_LAYOUT_STABLE)
        } else {
            window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_FULLSCREEN)
            window.decorView.systemUiVisibility = 0
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) activationController?.onStreamFocus()
        if (hasFocus && fullScreenPlayback) immersivePlayback(true)
    }

    private var fullscreenLayer: FrameLayout? = null
    private var fullscreenView: PlayerView? = null
    private var fullscreenPreview: PlayerView? = null
    private var fullscreenPreviousFocus: View? = null
    private var previewEntryUrl = ""

    private fun findPlayerView(node:View, engine:ExoPlayer?):PlayerView? {
        if(engine==null) return null
        if(node is PlayerView && node.player===engine) return node
        if(node is android.view.ViewGroup) for(n in 0 until node.childCount) findPlayerView(node.getChildAt(n),engine)?.let { return it }
        return null
    }

    private fun exitFullScreen() {
        val layer=fullscreenLayer ?: return
        val engine=player
        val view=fullscreenView
        val preview=fullscreenPreview
        if(engine!=null && view!=null && preview!=null && preview.isAttachedToWindow) {
            androidx.media3.ui.PlayerView.switchTargetView(engine,view,preview)
        } else {
            view?.player=null
            engine?.release()
            player=null
        }
        val host=layer.parent as? android.view.ViewGroup
        host?.removeView(layer)
        if(host!=null) for(n in 0 until host.childCount) host.getChildAt(n).importantForAccessibility=View.IMPORTANT_FOR_ACCESSIBILITY_AUTO
        fullScreenPlayback=false
        immersivePlayback(false)
        fullscreenLayer=null; fullscreenView=null; fullscreenPreview=null
        fullscreenPreviousFocus?.let { if(it.isAttachedToWindow) it.requestFocus() }
        fullscreenPreviousFocus=null
    }

    private fun play(entry: MediaEntry) {
        if (!requireLicense()) return
        if (entry.url.isBlank()) {
            toast("Esta série precisa de seleção de temporada e episódio. Recurso em desenvolvimento.")
            return
        }
        if (fullScreenPlayback) return
        val host = findViewById<android.widget.FrameLayout>(android.R.id.content)
        val focusBefore = currentFocus
        val engineBefore = player
        val previewBefore = findPlayerView(host, engineBefore)
        val reuse = engineBefore != null && previewBefore != null && previewEntryUrl == entry.url
        val overlay = FrameLayout(this).apply { setBackgroundColor(Color.BLACK); isClickable = true }
        fullscreenLayer = overlay
        fullscreenPreviousFocus = focusBefore
        fullscreenPreview = if(reuse) previewBefore else null
        if(!reuse) {
            previewBefore?.player = null
            engineBefore?.release()
            player = null
        }
        fullScreenPlayback = true
        immersivePlayback(true)
        val view = PlayerView(this).apply {
            useController = true
            controllerShowTimeoutMs = 4000
            controllerHideOnTouch = true
            // Fullscreen reference: preserve the entire source image and its aspect ratio.
            resizeMode = androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT
            setBackgroundColor(Color.BLACK)
        }
        overlay.addView(view, FrameLayout.LayoutParams(-1,-1))
        val backButton = text("←",24f,true,Color.WHITE).apply {
            gravity=Gravity.CENTER
            background=shape(Color.argb(190,20,15,30),12,orange)
            contentDescription="Voltar para a tela menor"
            isFocusable=true
            setOnClickListener { exitFullScreen() }
        }
        overlay.addView(backButton,FrameLayout.LayoutParams(dp(48),dp(44),Gravity.TOP or Gravity.START).apply { topMargin=dp(12); leftMargin=dp(12) })
        if(entry.kind=="Séries") {
            val index=episodeQueue.indexOfFirst { it.url==entry.url }
            val starter=episodeStarter
            if(index>=0 && starter!=null) {
                val controls=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL }
                fun episodeButton(label: String, offset: Int) {
                    val target=episodeQueue.getOrNull(index+offset)
                    val control=text(label,13f,true,Color.WHITE).apply {
                        gravity=Gravity.CENTER; background=shape(Color.argb(200,20,15,30),8,orange)
                        isEnabled=target!=null; isFocusable=target!=null; alpha=if(target!=null) 1f else 0.4f
                        if(target!=null) setOnClickListener {
                            exitFullScreen()
                            starter(target)
                            if(previewEntryUrl==target.url && player!=null) play(target)
                        }
                    }
                    controls.addView(control,LinearLayout.LayoutParams(dp(132),dp(44)).apply { leftMargin=dp(6) })
                }
                episodeButton("⏮ Anterior",-1); episodeButton("Próximo ⏭",1)
                overlay.addView(controls,FrameLayout.LayoutParams(-2,-2,Gravity.TOP or Gravity.END).apply { topMargin=dp(12); rightMargin=dp(12) })
            }
        }
        host.addView(overlay, FrameLayout.LayoutParams(-1,-1))
        fullscreenView = view
        for(n in 0 until host.childCount-1) host.getChildAt(n).importantForAccessibility=View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        view.isFocusable=true
        view.requestFocus()
        try {
            if(reuse && engineBefore!=null && previewBefore!=null) {
                androidx.media3.ui.PlayerView.switchTargetView(engineBefore,previewBefore,view)
                view.resizeMode=androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT
                view.keepScreenOn=previewBefore.keepScreenOn
            } else player = compatiblePlayer(view, entry)
            history.remove(entry.url)
            history.add(0, entry.url)
            while (history.size > 100) history.removeAt(history.lastIndex)
            getPreferences(MODE_PRIVATE).edit().putString("history", history.joinToString("\n")).apply()
        } catch (e: Exception) { toast("Não foi possível iniciar a reprodução") }
    }

    override fun onResume() {
        super.onResume()
        if (isFinishing || isDestroyed) return
        activationController?.let { it.resumeFromPortal(); it.resumeStream(); return }
        if (!licenseValid()) {
            revokeLicense()
            return
        }
        licenseHandler.removeCallbacks(licenseWatch)
        licenseHandler.post(licenseWatch)
    }

    override fun onPause() {
        player?.pause()
        super.onPause()
    }

    override fun onDestroy() { licenseGeneration++; licenseHandler.removeCallbacks(licenseWatch); licenseWorker.shutdownNow(); activationController?.close(); activationController=null; epgExecutor.shutdownNow(); artExecutor.shutdownNow(); artCache.evictAll(); player?.release(); player = null; super.onDestroy() }
    override fun dispatchKeyEvent(event: android.view.KeyEvent): Boolean {
        if (event.keyCode == android.view.KeyEvent.KEYCODE_BACK && (fullscreenLayer != null || fullScreenPlayback)) {
            if (event.action == android.view.KeyEvent.ACTION_UP && !event.isCanceled) onBackPressed()
            return true
        }
        return super.dispatchKeyEvent(event)
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (!licenseValid()) { super.onBackPressed(); return }
        if (fullscreenLayer != null) { exitFullScreen(); return }
        if (fullScreenPlayback) {
            fullScreenPlayback = false
            immersivePlayback(false)
            return
        }
        if(currentPage!="Início") home() else super.onBackPressed()
    }
}
