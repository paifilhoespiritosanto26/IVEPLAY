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
                        val state = licensingClient().activationStatus()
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
    private val orange = Color.rgb(236, 24, 36)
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
        IveLicenseClient(this, BuildConfig.LICENSE_PILOT_URL, "premium") { enrollmentProvider.invoke() }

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

    @Volatile private var artworkGeneration = 0
    private fun begin(page: String, menu: Boolean = true, fixedPanel: Boolean = false) {
        activationController?.close(); activationController=null
        episodeQueue=emptyList(); episodeStarter=null
        if (fullscreenLayer != null) exitFullScreen()
        else if (fullScreenPlayback) {
            fullScreenPlayback = false
            immersivePlayback(false)
        }
        artworkGeneration++
        artExecutor.queue.clear()
        val previousPlayer = player
        player = null
        previousPlayer?.pause()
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
        if (page == "Início") backdrop.addView(premiumCleanBackdrop(), FrameLayout.LayoutParams(-1,-1))
        else backdrop.background = GradientDrawable(GradientDrawable.Orientation.TL_BR,intArrayOf(0xFF300609.toInt(),0xFF050506.toInt(),0xFF080708.toInt(),0xFF50090D.toInt()))
        if (fixedPanel) backdrop.addView(root, FrameLayout.LayoutParams(-1,-1)) else {
            val scroll = ScrollView(this).apply { isFillViewport = true; addView(root) }
            backdrop.addView(scroll, FrameLayout.LayoutParams(-1,-1))
        }
        setContentView(backdrop)
        if (menu) header(page)
        val screen = root
        screen.post { if(root === screen && currentFocus == null) firstRemoteFocus(screen)?.requestFocus() }
        if(previousPlayer != null) android.os.Handler(android.os.Looper.getMainLooper()).post { previousPlayer.release() }
    }

    private fun firstRemoteFocus(view: View): View? {
        if(view.visibility != View.VISIBLE || !view.isEnabled) return null
        if(view is android.view.ViewGroup) for(i in 0 until view.childCount) firstRemoteFocus(view.getChildAt(i))?.let { return it }
        return if(view.isFocusable && view !is android.view.ViewGroup) view else null
    }

    override fun dispatchKeyEvent(event: android.view.KeyEvent): Boolean {
        if (event.keyCode == android.view.KeyEvent.KEYCODE_BACK && (fullscreenLayer != null || fullScreenPlayback)) {
            if (event.action == android.view.KeyEvent.ACTION_UP && !event.isCanceled) onBackPressed()
            return true
        }
        if(event.action == android.view.KeyEvent.ACTION_DOWN) {
            val active = player
            when(event.keyCode) {
                android.view.KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE -> if(active != null) { if(active.isPlaying) active.pause() else active.play(); return true }
                android.view.KeyEvent.KEYCODE_MEDIA_PLAY -> if(active != null) { active.play(); return true }
                android.view.KeyEvent.KEYCODE_MEDIA_PAUSE -> if(active != null) { active.pause(); return true }
                android.view.KeyEvent.KEYCODE_MEDIA_STOP -> if(active != null) { active.pause(); return true }
                android.view.KeyEvent.KEYCODE_MENU -> { settings(); return true }
            }
        }
        return super.dispatchKeyEvent(event)
    }

    private fun premiumTopMenu(bar: LinearLayout, page: String) {
        listOf("⌂" to "Início","TV" to "TV ao Vivo","Filmes" to "Filmes","Séries" to "Séries","⚙" to "Configurações").forEach { (label,destination) ->
            bar.addView(text(label,12f,true,if(page==destination) orange else Color.WHITE).apply {
                gravity=Gravity.CENTER
                isFocusable=true
                background=android.graphics.drawable.StateListDrawable().apply {
                    addState(intArrayOf(android.R.attr.state_focused),shape(Color.argb(155,95,25,30),5,Color.WHITE))
                    addState(intArrayOf(),shape(if(page==destination) Color.argb(90,90,15,20) else Color.TRANSPARENT,5))
                }
                contentDescription=destination
                setOnClickListener { if(page!=destination) navigate(destination) }
            },LinearLayout.LayoutParams(0,dp(34),if(label=="Filmes"||label=="Séries") 1.3f else 1f))
        }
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

    private fun header(page: String) {
        val bar=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL }
        if(page != "Início") bar.addView(categoryBackButton(),LinearLayout.LayoutParams(dp(42),dp(38)))
        premiumTopMenu(bar,page)
        bar.addView(proTile("⌕",orange) { catalog("Buscar") },LinearLayout.LayoutParams(dp(36),dp(34)))
        val brandId=resources.getIdentifier("premium_logo","drawable",packageName)
        if(brandId!=0) bar.addView(ImageView(this).apply { setImageResource(brandId); scaleType=ImageView.ScaleType.FIT_END; contentDescription="IVE PLAY PREMIUM" },LinearLayout.LayoutParams(dp(100),dp(36)))
        root.addView(bar)
        if(page !in listOf("Início","TV ao Vivo","Filmes","Séries","Esportes","Infantil")) root.addView(text(page,20f,true))
    }

    private fun button(title: String, color: Int = orange, action: () -> Unit) {
        val view = text(title, 15f, true).apply {
            gravity = Gravity.CENTER
            background = android.graphics.drawable.StateListDrawable().apply { addState(intArrayOf(android.R.attr.state_focused), shape(Color.rgb(95,20,25), 14, Color.WHITE)); addState(intArrayOf(), shape(color, 14, orange)) }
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
            background = android.graphics.drawable.StateListDrawable().apply {
                addState(intArrayOf(android.R.attr.state_focused),shape(Color.argb(180,75,75,78),28,Color.WHITE))
                addState(intArrayOf(),shape(Color.argb(110,58,58,62),28,Color.GRAY))
            }
            if (password) inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD
        }
        root.addView(input, LinearLayout.LayoutParams(-1, dp(44)).apply { bottomMargin = dp(7) })
        return input
    }

    private fun showMenu() {
        begin("Menu", false)
        root.addView(text("IVE PLAY PREMIUM  •  MENU", 24f, true, orange))
        gap(16)
        listOf("Início", "TV ao Vivo", "Filmes", "Séries", "Esportes", "Infantil", "Favoritos", "Histórico", "Buscar", "Configurações").forEach { page ->
            button(page, if (page == currentPage) orange else panel) { drawerOpen = false; navigate(page) }
        }
    }

    private var navigationRequest = 0
    private fun navigate(page: String) {
        val request = ++navigationRequest
        val screen = root
        screen.postOnAnimation {
            if(request != navigationRequest || root !== screen || isDestroyed) return@postOnAnimation
            navigateNow(page)
        }
    }

    private fun navigateNow(page: String) {
        when (page) {
            "Início" -> home()
            "Configurações" -> settings()
            "Jogos" -> games()
            else -> catalog(page)
        }
    }

    private val epgExecutor = java.util.concurrent.Executors.newFixedThreadPool(2)

    private fun proTile(label: String, color: Int, action: () -> Unit): TextView =
        text(label, 13f, true).apply {
            gravity = Gravity.CENTER
            background = android.graphics.drawable.StateListDrawable().apply {
                addState(intArrayOf(android.R.attr.state_focused), shape(Color.rgb(85,22,26),12,Color.WHITE))
                addState(intArrayOf(),GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,intArrayOf(0xFF29282B.toInt(),0xFF141315.toInt())).apply { cornerRadius=dp(7).toFloat(); setStroke(dp(1),0xFF353337.toInt()) })
            }
            isFocusable = true
            setOnClickListener { action() }
        }

    private var premiumFeature: FrameLayout? = null
    private var premiumExpiry: TextView? = null
    private var expirySession = -1
    private var expiryLabel = "Vencimento: não informado"

    private fun premiumCleanBackdrop(): View = object : View(this) {
        private val brush = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
        override fun onDraw(canvas: android.graphics.Canvas) {
            val w=width.toFloat(); val h=height.toFloat()
            if(w<=0f || h<=0f) return
            brush.style=android.graphics.Paint.Style.FILL
            brush.shader=android.graphics.LinearGradient(0f,0f,w,h,intArrayOf(0xFF210307.toInt(),0xFF080708.toInt(),0xFF080708.toInt(),0xFF320508.toInt()),floatArrayOf(0f,0.33f,0.68f,1f),android.graphics.Shader.TileMode.CLAMP)
            canvas.drawRect(0f,0f,w,h,brush)
            fun ribbon(top:Boolean) {
                val p=android.graphics.Path()
                if(top) { p.moveTo(0f,h*0.32f); p.cubicTo(w*0.18f,h*0.06f,w*0.40f,h*0.15f,w*0.52f,-h*0.04f); p.lineTo(w*0.29f,-h*0.04f); p.cubicTo(w*0.14f,h*0.07f,w*0.08f,h*0.03f,0f,h*0.13f) }
                else { p.moveTo(w,h*0.70f); p.cubicTo(w*0.85f,h*0.96f,w*0.66f,h*0.88f,w*0.47f,h*1.04f); p.lineTo(w*0.76f,h*1.04f); p.cubicTo(w*0.89f,h*0.96f,w*0.96f,h*0.94f,w,h*0.87f) }
                p.close()
                brush.shader=android.graphics.LinearGradient(0f,0f,w,h,intArrayOf(0xFFB60914.toInt(),0xFF210408.toInt(),0xFFD11019.toInt()),null,android.graphics.Shader.TileMode.CLAMP)
                canvas.drawPath(p,brush)
            }
            ribbon(true); ribbon(false)
            val y=h*0.83f
            brush.shader=android.graphics.LinearGradient(0f,y-h*0.03f,0f,y+h*0.03f,intArrayOf(0x00FF1020,0x55FF1020,0x00FF1020),null,android.graphics.Shader.TileMode.CLAMP)
            canvas.drawRect(0f,y-h*0.03f,w,y+h*0.03f,brush)
            brush.shader=android.graphics.LinearGradient(0f,y,w,y,intArrayOf(0x00FF2020,0xFFD71520.toInt(),0x33FF2020,0xFFB01018.toInt(),0x00FF2020),null,android.graphics.Shader.TileMode.CLAMP)
            canvas.drawRect(0f,y-1f,w,y+1f,brush)
            brush.shader=null
        }
    }

    private fun premiumLineIcon(symbol: String): View = object : View(this) {
        private val pen = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
            color=Color.WHITE; style=android.graphics.Paint.Style.STROKE; strokeWidth=2.8f
            strokeCap=android.graphics.Paint.Cap.ROUND; strokeJoin=android.graphics.Paint.Join.ROUND
        }
        override fun onDraw(c: android.graphics.Canvas) {
            super.onDraw(c)
            val z=minOf(width,height)/100f
            c.save(); c.translate((width-100*z)/2,(height-100*z)/2); c.scale(z,z)
            fun l(x:Float,y:Float,a:Float,b:Float)=c.drawLine(x,y,a,b,pen)
            fun r(x:Float,y:Float,a:Float,b:Float,rr:Float=2f)=c.drawRoundRect(x,y,a,b,rr,rr,pen)
            fun o(x:Float,y:Float,rr:Float)=c.drawCircle(x,y,rr,pen)
            fun p(vararg xy:Float, close:Boolean=true) {
                val path=android.graphics.Path(); path.moveTo(xy[0],xy[1])
                for(k in 2 until xy.size step 2) path.lineTo(xy[k],xy[k+1])
                if(close) path.close(); c.drawPath(path,pen)
            }
            when(symbol) {
                "▣" -> {
                    r(5f,12f,92f,72f); r(11f,18f,86f,65f)
                    o(47f,41f,12f); p(43f,34f,54f,41f,43f,48f)
                    l(37f,73f,37f,83f); l(60f,73f,60f,83f); l(27f,84f,69f,84f)
                    r(78f,54f,91f,92f,5f); o(84.5f,62f,2f)
                    for(y in listOf(70f,76f,82f)) { o(81f,y,0.8f); o(87f,y,0.8f) }
                }
                "▤" -> {
                    p(11f,34f,63f,34f,57f,81f,20f,81f)
                    for(x in listOf(25f,36f,47f)) l(x,36f,x+2,78f)
                    r(9f,28f,65f,35f)
                    val path=android.graphics.Path(); path.moveTo(12f,28f)
                    path.cubicTo(6f,20f,16f,13f,22f,18f); path.cubicTo(20f,7f,34f,6f,39f,14f)
                    path.cubicTo(46f,5f,57f,12f,56f,19f); path.cubicTo(66f,15f,72f,23f,63f,28f)
                    c.drawPath(path,pen)
                    for(x in listOf(20f,33f,47f,57f)) o(x,23f,1f)
                    p(66f,48f,94f,48f,89f,84f,71f,84f); r(64f,43f,96f,49f)
                    p(79f,43f,84f,28f,94f,28f,close=false); l(70f,58f,92f,58f)
                    r(6f,72f,35f,91f); l(17f,74f,17f,89f); p(22f,77f,30f,81f,22f,86f)
                }
                "▷" -> {
                    r(9f,37f,61f,84f); p(9f,30f,71f,7f,76f,20f,14f,44f)
                    for(x in listOf(20f,34f,48f,62f)) l(x,27f-(x-20f)*0.37f,x-5f,41f-(x-20f)*0.37f)
                    l(12f,51f,60f,51f); l(14f,65f,36f,65f); l(14f,75f,36f,75f)
                    o(68f,67f,25f); o(68f,67f,20f); o(68f,67f,4f)
                    for(k in 0..4) { val t=k*6.2831853/5; o(68f+(kotlin.math.cos(t)*12).toFloat(),67f+(kotlin.math.sin(t)*12).toFloat(),4.5f) }
                }
                "⚽" -> {
                    r(8f,15f,77f,81f,6f); l(9f,34f,76f,34f)
                    for(x in listOf(25f,59f)) { r(x-3,7f,x+3,25f,3f) }
                    for(x in listOf(20f,35f,50f)) for(y in listOf(45f,58f,71f)) r(x,y,x+7,y+6,0f)
                    pen.style=android.graphics.Paint.Style.FILL; pen.color=0xFF161517.toInt(); c.drawCircle(74f,70f,23f,pen)
                    pen.style=android.graphics.Paint.Style.STROKE; pen.color=Color.WHITE
                    o(74f,70f,23f); p(74f,59f,84f,66f,80f,78f,68f,78f,64f,66f)
                    l(74f,59f,74f,47f); l(84f,66f,95f,62f); l(80f,78f,87f,90f); l(68f,78f,61f,90f); l(64f,66f,52f,62f)
                }
                "⚙" -> {
                    val a=mutableListOf<Float>()
                    for(k in 0..31) { val t=k*6.2831853/32; val rad=if(k%4 in 1..2) 34f else 28f; a.add(39f+rad*kotlin.math.cos(t).toFloat()); a.add(41f+rad*kotlin.math.sin(t).toFloat()) }
                    p(*a.toFloatArray()); o(39f,41f,17f)
                    pen.style=android.graphics.Paint.Style.FILL; pen.color=0xFF161517.toInt(); c.drawRoundRect(49f,48f,94f,89f,6f,6f,pen)
                    pen.style=android.graphics.Paint.Style.STROKE; pen.color=Color.WHITE
                    r(49f,48f,94f,89f,6f)
                    for((y,x) in listOf(59f to 65f,69f to 82f,79f to 70f)) { l(56f,y,x-4,y); o(x,y,4f); l(x+4,y,88f,y) }
                }
                "↻" -> {
                    c.drawArc(15f,14f,85f,84f,195f,150f,false,pen); c.drawArc(15f,14f,85f,84f,15f,150f,false,pen)
                    p(11f,34f,16f,48f,27f,36f,close=false); p(73f,62f,84f,50f,89f,64f,close=false)
                    p(39f,32f,55f,32f,64f,41f,64f,69f,39f,69f); l(54f,32f,54f,42f); l(54f,42f,64f,42f)
                    l(45f,49f,58f,49f); l(45f,56f,58f,56f); l(45f,63f,58f,63f)
                }
                "⇥" -> {
                    p(18f,17f,54f,10f,54f,85f,18f,76f); p(54f,17f,70f,17f,70f,37f,close=false)
                    p(70f,61f,70f,83f,54f,83f,close=false); o(45f,49f,1.6f)
                    l(61f,49f,94f,49f); p(81f,37f,94f,49f,81f,61f,close=false)
                }
            }
            c.restore()
        }
    }

    private fun premiumTile(symbol: String, label: String, size: Float = 32f, action: () -> Unit): LinearLayout =
        LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(dp(6),dp(4),dp(6),dp(4))
            background = android.graphics.drawable.StateListDrawable().apply {
                addState(intArrayOf(android.R.attr.state_focused),shape(Color.argb(190,100,28,32),7,Color.WHITE))
                addState(intArrayOf(),GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,intArrayOf(0xF52B292D.toInt(),0xF51A181B.toInt())).apply { cornerRadius=dp(7).toFloat(); setStroke(dp(1),0xFF393236.toInt()) })
            }
            isFocusable = true
            contentDescription = label
            val lineArt = symbol in listOf("▣","▤","▷","⚽","⚙","↻","⇥")
            val homeTile = currentPage == "Início"
            if(lineArt && homeTile) {
                val quick = symbol=="↻" || symbol=="⇥"
                addView(premiumLineIcon(symbol),LinearLayout.LayoutParams(-1,0,1f))
                if(!quick) addView(text(label,if(symbol=="▣") 21f else 17f,true).apply { gravity=Gravity.CENTER; setPadding(0,dp(4),0,dp(8)) })
            } else {
                addView(text(symbol,size,true).apply { gravity=Gravity.CENTER })
                addView(text(label,14f,false).apply { gravity=Gravity.CENTER; setPadding(0,dp(4),0,0) })
            }
            setOnClickListener { action() }
        }

    private fun home() {
        if (!requireLicense()) return
        begin("Início", false, true)
        root.setPadding(dp(28),dp(8),dp(28),dp(8))
        root.gravity = Gravity.CENTER
        val logoId = resources.getIdentifier("premium_logo","drawable",packageName)
        if(logoId!=0) root.addView(ImageView(this).apply { setImageResource(logoId); scaleType=ImageView.ScaleType.FIT_CENTER; contentDescription="IVE PLAY PREMIUM" },LinearLayout.LayoutParams(dp(210),dp(52)))
        else root.addView(text("IVE PLAY PREMIUM",24f,true).apply { gravity=Gravity.CENTER },LinearLayout.LayoutParams(-1,dp(52)))
        gap(8)
        val board=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER }
        root.addView(board,LinearLayout.LayoutParams(-1,0,1f))
        board.addView(premiumTile("▣","TV ao Vivo",54f) { navigate("TV ao Vivo") },LinearLayout.LayoutParams(0,-1,1.35f).apply { rightMargin=dp(8) })
        val middle=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL }
        board.addView(middle,LinearLayout.LayoutParams(0,-1,1.8f).apply { rightMargin=dp(8) })
        listOf(listOf(Triple("▤","Filmes","Filmes"),Triple("▷","Séries","Séries")),listOf(Triple("⚽","Esportes","Esportes"),Triple("⚙","Ajustes","Configurações"))).forEachIndexed { index,batch ->
            val line=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL }
            middle.addView(line,LinearLayout.LayoutParams(-1,0,1f).apply { if(index==0) bottomMargin=dp(6) })
            batch.forEachIndexed { col,(symbol,label,page) ->
                line.addView(premiumTile(symbol,label) { if(page=="Esportes") sportsGuide() else navigate(page) },LinearLayout.LayoutParams(0,-1,1f).apply { if(col==0) rightMargin=dp(6) })
            }
        }
        val right=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL }
        board.addView(right,LinearLayout.LayoutParams(0,-1,1.9f))
        val feature=FrameLayout(this).apply { background=shape(Color.argb(140,22,18,20),7); clipToOutline=true }
        premiumFeature=feature
        right.addView(feature,LinearLayout.LayoutParams(-1,0,3.4f).apply { bottomMargin=dp(6) })
        val quick=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL }
        right.addView(quick,LinearLayout.LayoutParams(-1,0,1f))
        quick.addView(premiumTile("↻","Atualizar",20f) { if(apiBase.isBlank()) xtreamLogin(false,true) else xtreamLogin() },LinearLayout.LayoutParams(0,-1,1f).apply { rightMargin=dp(6) })
        quick.addView(premiumTile("⇥","Sair",20f) {
            android.app.AlertDialog.Builder(this).setMessage("Desconectar e apagar o acesso salvo?").setNegativeButton("Cancelar",null).setPositiveButton("Sair") { _,_ ->
                forgetLogin(); catalogSession++; pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear(); items.clear(); apiBase=""; streamBase=""; streamCredentials=""; xtreamLogin()
            }.show()
        },LinearLayout.LayoutParams(0,-1,1f))
        gap(8)
        premiumExpiry=text(if(expirySession==catalogSession) expiryLabel else "Vencimento: não informado",14f,true).apply { gravity=Gravity.CENTER }
        root.addView(premiumExpiry,LinearLayout.LayoutParams(-1,dp(28)))
        refreshHomeHighlights()
        val session=catalogSession
        val api=apiBase
        if(api.isNotBlank() && expirySession!=session) {
            expirySession=session
            expiryLabel="Vencimento: consultando..."
            premiumExpiry?.text=expiryLabel
            thread {
                val label=try {
                    val data=org.json.JSONObject(download(api,5000,7000)).optJSONObject("user_info")
                    val expires=data?.optString("exp_date")?.toLongOrNull()
                    if(expires!=null && expires>0 && expires<253402300799L) "Vencimento: "+java.text.SimpleDateFormat("dd/MM/yyyy",java.util.Locale.getDefault()).format(java.util.Date(expires*1000L)) else "Vencimento: não informado"
                } catch (_: Exception) { "Vencimento: não informado" }
                runOnUiThread { if(session==catalogSession && !isDestroyed) { expiryLabel=label; premiumExpiry?.text=label } }
            }
        }
    }

    private data class PremiumEvent(val channel: MediaEntry, val title: String, val start: Long, val end: Long)
    private val bannerExecutor=java.util.concurrent.Executors.newFixedThreadPool(2)
    private var bannerGeneration=0
    private var bannerSession=-1
    private var bannerFetchedAt=0L
    private var bannerEvents=emptyList<PremiumEvent>()
    private var bannerLoading=false

    private fun refreshHomeHighlights() {
        val feature=premiumFeature ?: return
        if(currentPage!="Início") return
        val generation=++bannerGeneration
        val session=catalogSession
        val api=apiBase
        val now=System.currentTimeMillis()/1000
        if(bannerSession!=session) {
            bannerSession=session; bannerFetchedAt=0L; bannerEvents=emptyList(); bannerLoading=false
        }
        fun active()= !isDestroyed && currentPage=="Início" && premiumFeature===feature && feature.isAttachedToWindow && generation==bannerGeneration && session==catalogSession
        fun show(index:Int) {
            if(!active()) return
            val events=bannerEvents.filter { it.end>System.currentTimeMillis()/1000 }
            val event=events.getOrNull(if(events.isEmpty()) 0 else index%events.size)
            feature.removeAllViews()
            feature.background=GradientDrawable(GradientDrawable.Orientation.TL_BR,intArrayOf(0xFF26090D.toInt(),0xFF111114.toInt(),0xFF450A10.toInt())).apply { cornerRadius=dp(7).toFloat() }
            val details=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER; setPadding(dp(7),dp(4),dp(7),dp(4)) }
            details.addView(text("AGENDA ESPORTIVA",11f,true,0xFFFF565D.toInt()).apply { gravity=Gravity.CENTER })
            if(event!=null) {
                val icon=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER }
                if(validUrl(event.channel.artwork)) artwork(event.channel,icon,42) else icon.addView(premiumLineIcon("⚽"),LinearLayout.LayoutParams(-1,dp(42)))
                details.addView(icon,LinearLayout.LayoutParams(-1,dp(45)))
                details.addView(text(event.title,16f,true).apply { gravity=Gravity.CENTER; maxLines=3; ellipsize=android.text.TextUtils.TruncateAt.END })
                val date=java.text.SimpleDateFormat("dd/MM • HH:mm",java.util.Locale("pt","BR")).apply { timeZone=java.util.TimeZone.getTimeZone("America/Sao_Paulo") }.format(java.util.Date(event.start*1000))
                details.addView(text(if(System.currentTimeMillis()/1000 in event.start until event.end) "AGORA • $date" else date,12f,true,0xFFFF6767.toInt()).apply { gravity=Gravity.CENTER })
                details.addView(text(event.channel.name,10f,false).apply { gravity=Gravity.CENTER; maxLines=1 })
                details.addView(text("${index%events.size+1} / ${events.size}  •  Ver agenda",10f,false,muted).apply { gravity=Gravity.CENTER })
            } else {
                details.addView(premiumLineIcon("⚽"),LinearLayout.LayoutParams(-1,0,1f))
                details.addView(text(if(bannerLoading) "Consultando programação..." else "Confira os canais esportivos",15f,true).apply { gravity=Gravity.CENTER; maxLines=2 })
                details.addView(text("Ver agenda esportiva",11f,false).apply { gravity=Gravity.CENTER })
            }
            feature.addView(details,FrameLayout.LayoutParams(-1,-1))
            feature.isFocusable=true
            feature.setOnClickListener { sportsGuide() }
        }
        fun rotate(index:Int) {
            if(!active()) return
            show(index)
            feature.postDelayed({ if(active()) rotate(index+1) },8000)
        }
        val channels=filtered("Esportes").filter { !restricted(it) && it.streamId.isNotBlank() }.distinctBy { it.streamId }.take(12)
        if(api.isNotBlank() && channels.isNotEmpty() && !bannerLoading && now-bannerFetchedAt>=900) {
            bannerLoading=true
            bannerFetchedAt=now
            bannerExecutor.execute {
                val events=mutableListOf<PremiumEvent>()
                val sportPattern=Regex("(?i)(futebol|football|soccer|campeonato|brasileir|libertadores|champions|copa|liga|premier|bundesliga|\\bvs\\b|\\s[x×]\\s)")
                for(channel in channels) {
                    if(Thread.currentThread().isInterrupted) break
                    try {
                        val data=org.json.JSONObject(download("$api&action=get_short_epg&stream_id=${URLEncoder.encode(channel.streamId,"UTF-8")}&limit=30",3000,4000))
                        val list=data.optJSONArray("epg_listings") ?: JSONArray()
                        for(n in 0 until list.length()) {
                            val row=list.optJSONObject(n) ?: continue
                            val start=row.optString("start_timestamp").toLongOrNull() ?: continue
                            val end=row.optString("stop_timestamp").toLongOrNull() ?: continue
                            if(end<=now || start>now+172800 || end<=start) continue
                            val raw=row.optString("title")
                            val title=try { String(android.util.Base64.decode(raw,android.util.Base64.DEFAULT),Charsets.UTF_8).takeIf { it.isNotBlank() && !it.contains('�') && it.none { c->c.isISOControl() } } ?: raw } catch(_:Exception) { raw }
                            if(title.isNotBlank() && sportPattern.containsMatchIn(title) && !adultLabelPattern.containsMatchIn(title.lowercase(java.util.Locale.ROOT))) events.add(PremiumEvent(channel,title,start,end))
                        }
                    } catch(_:Exception) {}
                }
                runOnUiThread {
                    if(!isDestroyed && session==catalogSession) {
                        bannerLoading=false
                        bannerEvents=events.sortedBy { it.start }.distinctBy { it.title.lowercase(java.util.Locale.ROOT) to it.start }.take(20)
                        if(currentPage=="Início") refreshHomeHighlights()
                    }
                }
            }
        }
        feature.post { rotate(0) }
        feature.postDelayed({ if(active()) refreshHomeHighlights() },900000)
    }

    private val adultLabelPattern = Regex("""(^|[^a-z0-9])(adulto[s]?|adult|xxx|18\+|porn[oô]?|er[oó]tic[oa]s?)([^a-z0-9]|$)""")
    private fun restricted(entry: MediaEntry): Boolean {
        val label = (entry.group + " " + entry.name).lowercase(java.util.Locale.ROOT)
        return adultLabelPattern.containsMatchIn(label)
    }

    private fun parentalEnabled(): Boolean = getPreferences(MODE_PRIVATE).contains("parental_hash")

    private fun pinHash(pin: String, salt: ByteArray): String {
        val spec = javax.crypto.spec.PBEKeySpec(pin.toCharArray(),salt,120000,256)
        return try {
            android.util.Base64.encodeToString(javax.crypto.SecretKeyFactory.getInstance("PBKDF2WithHmacSHA1").generateSecret(spec).encoded,android.util.Base64.NO_WRAP)
        } finally { spec.clearPassword() }
    }

    private fun parentalSettings() {
        val prefs = getPreferences(MODE_PRIVATE)
        val enabled = parentalEnabled()
        val form = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(20),dp(8),dp(20),dp(8)) }
        fun pinField(hintText: String): EditText = EditText(this).apply {
            hint = hintText
            inputType = android.text.InputType.TYPE_CLASS_NUMBER or android.text.InputType.TYPE_NUMBER_VARIATION_PASSWORD
            filters = arrayOf(android.text.InputFilter.LengthFilter(8))
            form.addView(this)
        }
        val current = if(enabled) pinField("PIN atual") else null
        val next = pinField("Novo PIN (4 a 8 dígitos)")
        val confirmation = pinField("Confirme o novo PIN")
        val dialog = android.app.AlertDialog.Builder(this)
            .setTitle(if(enabled) "Alterar controle parental" else "Ativar controle parental")
            .setMessage("Oculta e bloqueia conteúdo identificado como adulto pelos nomes e categorias da fonte. Não substitui a supervisão familiar.")
            .setView(form).setNegativeButton("Cancelar",null).setPositiveButton("Salvar",null)
            .apply { if(enabled) setNeutralButton("Desativar",null) }.create()
        fun validCurrent(): Boolean = if(!enabled) true else try {
            val salt = android.util.Base64.decode(prefs.getString("parental_salt",""),android.util.Base64.NO_WRAP)
            pinHash(current?.text.toString(),salt) == prefs.getString("parental_hash","")
        } catch (_: Exception) { false }
        dialog.setOnShowListener {
            dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if(!validCurrent()) { toast("PIN atual incorreto"); return@setOnClickListener }
                val pin = next.text.toString()
                if(pin.length !in 4..8 || !pin.all { it.isDigit() } || pin != confirmation.text.toString()) { toast("Informe e confirme um PIN de 4 a 8 dígitos"); return@setOnClickListener }
                val salt = ByteArray(16).apply { java.security.SecureRandom().nextBytes(this) }
                prefs.edit().putString("parental_salt",android.util.Base64.encodeToString(salt,android.util.Base64.NO_WRAP)).putString("parental_hash",pinHash(pin,salt)).apply()
                preparedCatalogs.clear(); player?.release(); player = null
                dialog.dismiss(); settings(); toast("Controle parental ativado")
            }
            if(enabled) dialog.getButton(android.app.AlertDialog.BUTTON_NEUTRAL).setOnClickListener {
                if(!validCurrent()) { toast("PIN atual incorreto"); return@setOnClickListener }
                prefs.edit().remove("parental_hash").remove("parental_salt").apply()
                preparedCatalogs.clear(); dialog.dismiss(); settings(); toast("Controle parental desativado")
            }
        }
        dialog.show()
    }

    private fun blocked(entry: MediaEntry): Boolean = parentalEnabled() && restricted(entry)

    private fun settings() {
        if (!requireLicense()) return
        addingList=false
        begin("Configurações")
        val prefs = getPreferences(MODE_PRIVATE)
        root.addView(text("AJUSTES",20f,true,Color.WHITE))
        root.addView(text("Perfil: " + prefs.getString("profile_name","").orEmpty().ifBlank { "Padrão" } + "  •  Itens carregados: " + items.size,13f,false,muted))
        gap(8)
        val options = listOf(
            Triple("ATUALIZAR LISTA",orange,{ val saved=savedLogin(); xtreamLogin(true,saved?.optString(1) == "__M3U__") }),
            Triple("ADICIONAR OUTRA LISTA",orange,{ addAnotherList() }),
            Triple("TROCAR DE LISTA",orange,{ switchSavedList() }),
            Triple("FAVORITOS",Color.rgb(255,212,56),{ catalog("Favoritos") }),
            Triple("HISTÓRICO",Color.rgb(20,158,245),{ catalog("Histórico") }),
            Triple("JOGOS",Color.rgb(183,71,245),{ games() }),
            Triple("REPRODUÇÃO",orange,{ playbackSettings() }),
            Triple("LIMPAR CACHE DE CAPAS",muted,{ artCache.evictAll(); preparedCatalogs.clear(); toast("Cache em memória limpo") }),
            Triple(if(parentalEnabled()) "CONTROLE PARENTAL • ATIVO" else "CONTROLE PARENTAL",orange,{ parentalSettings() }),
            Triple("LIMPAR HISTÓRICO",muted,{ android.app.AlertDialog.Builder(this).setMessage("Apagar histórico de reprodução?").setNegativeButton("Cancelar",null).setPositiveButton("Apagar") { _,_ -> history.clear(); prefs.edit().remove("history").apply(); toast("Histórico apagado") }.show(); Unit }),
            Triple("SAIR DO LOGIN",Color.rgb(255,64,88),{ android.app.AlertDialog.Builder(this).setMessage("Desconectar e apagar o acesso salvo?").setNegativeButton("Cancelar",null).setPositiveButton("Sair") { _,_ -> forgetLogin(); catalogSession++; pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear(); items.clear(); apiBase=""; streamBase=""; streamCredentials=""; xtreamLogin() }.show(); Unit })
        )
        val symbols=listOf("↻","+","⇄","☆","◷","▣","▶","↻","🔒","×","⇥")
        options.chunked(4).forEachIndexed { index,batch ->
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            batch.forEachIndexed { col,(label,_,action) -> row.addView(premiumTile(symbols.getOrElse(index*4+col) { "⚙" },label,27f,action),LinearLayout.LayoutParams(0,dp(84),1f).apply { rightMargin = dp(6); bottomMargin = dp(6) }) }
            repeat(4-batch.size) { row.addView(View(this),LinearLayout.LayoutParams(0,1,1f).apply { rightMargin=dp(6) }) }
            root.addView(row)
        }
        button("VOLTAR AO INÍCIO",panel) { home() }
    }

    private fun playbackSettings() {
        if (!requireLicense()) return
        begin("Reprodução")
        val prefs = getPreferences(MODE_PRIVATE)
        root.addView(text("AJUSTES DO PLAYER",20f,true,orange))
        val auto = CheckBox(this).apply { text = "Reproduzir automaticamente"; setTextColor(Color.WHITE); buttonTintList = ColorStateList.valueOf(orange); isChecked = prefs.getBoolean("player_autoplay",true); setOnCheckedChangeListener { _, checked -> prefs.edit().putBoolean("player_autoplay",checked).apply() } }
        root.addView(auto)
        val keepScreen = CheckBox(this).apply { text = "Manter tela ligada durante a reprodução"; setTextColor(Color.WHITE); buttonTintList = ColorStateList.valueOf(orange); isChecked = prefs.getBoolean("player_keep_screen",true); setOnCheckedChangeListener { _,checked -> prefs.edit().putBoolean("player_keep_screen",checked).apply() } }
        root.addView(keepScreen)
        root.addView(text("Ajuste de imagem",16f,true,orange))
        listOf("Original (sem cortes)" to 0,"Preencher tela (pode distorcer)" to 3,"Zoom (pode cortar bordas)" to 4).forEach { (label,mode) ->
            button((if(prefs.getInt("player_resize",0)==mode) "● " else "") + label,panel) {
                prefs.edit().putInt("player_resize",mode).apply()
                playbackSettings()
            }
        }
        button("VOLTAR",panel) { settings() }
    }

    private fun games() {
        begin("Jogos")
        root.addView(text("CENTRAL DE JOGOS • OFFLINE",23f,true,orange))
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        listOf("MEMÓRIA" to { memoryGame() },"JOGO DA VELHA" to { ticTacToe() },"DESAFIO DE MATEMÁTICA" to { mathGame() }).forEach { (label,action) ->
            row.addView(proTile(label,Color.rgb(20,158,245),action),LinearLayout.LayoutParams(0,dp(100),1f).apply { rightMargin = dp(8) })
        }
        root.addView(row)
        root.addView(text("Jogue sem internet, usando o toque ou o controle remoto.",14f,false,muted))
        button("VOLTAR AO INÍCIO",panel) { home() }
    }

    private fun ticTacToe() {
        begin("Jogos")
        root.addView(text("JOGO DA VELHA • 2 JOGADORES",20f,true,orange))
        val status = text("Vez de X",16f,true)
        root.addView(status)
        val board = Array(9) { "" }
        val views = mutableListOf<TextView>()
        val wins = listOf(listOf(0,1,2),listOf(3,4,5),listOf(6,7,8),listOf(0,3,6),listOf(1,4,7),listOf(2,5,8),listOf(0,4,8),listOf(2,4,6))
        var turn = "X"
        var finished = false
        for(y in 0..2) {
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            for(x in 0..2) {
                val i = y*3+x
                val tile = proTile("·",Color.rgb(20,158,245)) {
                    if(!finished && board[i].isBlank()) {
                        board[i] = turn
                        views[i].text = turn
                        views[i].setTextColor(if(turn == "X") orange else Color.rgb(20,158,245))
                        val win = wins.firstOrNull { line -> line.all { board[it] == turn } }
                        if(win != null) { finished = true; status.text = "$turn venceu!" }
                        else if(board.none { it.isBlank() }) { finished = true; status.text = "Empate!" }
                        else { turn = if(turn == "X") "O" else "X"; status.text = "Vez de $turn" }
                    }
                }
                tile.textSize = 26f
                views.add(tile)
                row.addView(tile,LinearLayout.LayoutParams(0,dp(45),1f).apply { rightMargin = dp(5); bottomMargin = dp(5) })
            }
            root.addView(row)
        }
        button("NOVA PARTIDA") { ticTacToe() }
        button("VOLTAR AOS JOGOS",panel) { games() }
    }

    private fun mathGame() {
        begin("Jogos")
        root.addView(text("DESAFIO DE MATEMÁTICA",22f,true,orange))
        val score = text("Pontos: 0 / 10",15f,true)
        val question = text("",28f,true)
        val feedback = text("",15f,true,orange)
        root.addView(score); root.addView(question); root.addView(feedback)
        val answers = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        root.addView(answers)
        var round = 0
        var points = 0
        fun next() {
            answers.removeAllViews()
            if(round == 10) { question.text = "Resultado: $points de 10"; feedback.text = "Desafio concluído!"; return }
            val a = (1..20).random()
            val b = (1..20).random()
            val correct = a+b
            question.text = "${round+1}/10  •  $a + $b = ?"
            val choices = (listOf(correct) + (2..40).filter { it != correct }.shuffled().take(3)).shuffled()
            choices.forEach { value ->
                answers.addView(proTile(value.toString(),Color.rgb(20,158,245)) {
                    round++
                    if(value == correct) { points++; feedback.text = "Correto!" } else feedback.text = "Resposta correta: $correct"
                    score.text = "Pontos: $points / 10"
                    next()
                },LinearLayout.LayoutParams(0,dp(60),1f).apply { rightMargin = dp(6) })
            }
        }
        next()
        button("REINICIAR") { mathGame() }
        button("VOLTAR AOS JOGOS",panel) { games() }
    }

    private fun memoryGame() {
        begin("Jogos")
        root.addView(text("JOGO DA MEMÓRIA",23f,true,orange))
        val status = text("Encontre os seis pares",15f,true)
        root.addView(status)
        val values = (1..6).flatMap { listOf(it,it) }.shuffled()
        val cards = mutableListOf<TextView>()
        val matched = mutableSetOf<Int>()
        var first = -1
        var busy = false
        var moves = 0
        val gameRoot = root
        for (rowIndex in 0..2) {
            val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
            for (col in 0..3) {
                val i = rowIndex * 4 + col
                val tile = proTile("?",Color.rgb(20,158,245)) {
                    if (!busy && i !in matched && i != first) {
                        cards[i].text = values[i].toString()
                        if (first == -1) first = i else {
                            moves++
                            val previous = first
                            first = -1
                            if (values[i] == values[previous]) {
                                matched.add(i); matched.add(previous)
                                cards[i].setTextColor(orange); cards[previous].setTextColor(orange)
                                status.text = if(matched.size == 12) "Parabéns! Você venceu em $moves jogadas." else "Pares: ${matched.size/2}/6  •  Jogadas: $moves"
                            } else {
                                busy = true
                                cards[i].postDelayed({
                                    if(root === gameRoot) { cards[i].text = "?"; cards[previous].text = "?"; busy = false }
                                },650)
                            }
                        }
                    }
                }
                tile.textSize = 25f
                cards.add(tile)
                row.addView(tile,LinearLayout.LayoutParams(0,dp(48),1f).apply { rightMargin = dp(5); bottomMargin = dp(5) })
            }
            root.addView(row)
        }
        button("NOVO JOGO") { memoryGame() }
        button("VOLTAR AOS JOGOS",panel) { games() }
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
        android.app.AlertDialog.Builder(this).setTitle("Adicionar outra lista").setItems(arrayOf("Xtream Codes","Lista M3U")) { _, which -> addingList=true; xtreamLogin(false,which==1) }.setNegativeButton("Cancelar") { _,_ -> addingList=false }.setOnCancelListener { addingList=false }.show()
    }

    private fun switchSavedList() {
        addingList=false
        val prefs=getPreferences(MODE_PRIVATE)
        val otherIv=prefs.getString("second_login_iv",null)
        val otherData=prefs.getString("second_login_data",null)
        val iv=prefs.getString("login_iv",null)
        val data=prefs.getString("login_data",null)
        if(otherIv==null || otherData==null || iv==null || data==null) {
            android.app.AlertDialog.Builder(this).setTitle("Trocar de lista").setItems(arrayOf("Xtream Codes","Lista M3U")) { _, which -> xtreamLogin(false,which==1) }.setNegativeButton("Cancelar",null).show()
            return
        }
        android.app.AlertDialog.Builder(this).setTitle("Trocar de lista").setItems(arrayOf("Usar outra lista salva","Substituir lista atual")) { _, which ->
            if(which==0) {
                if(prefs.edit().putString("login_iv",otherIv).putString("login_data",otherData).putString("second_login_iv",iv).putString("second_login_data",data).commit()) {
                    catalogSession++; pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear()
                    items.clear(); apiBase=""; streamBase=""; streamCredentials=""
                    restoreSession()
                } else toast("Não foi possível trocar de lista.")
            } else { android.app.AlertDialog.Builder(this).setTitle("Substituir lista atual").setItems(arrayOf("Xtream Codes","Lista M3U")) { _, type -> xtreamLogin(false,type==1) }.setNegativeButton("Cancelar",null).show() }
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
                if(isDestroyed || isFinishing || !requireLicense()) return@runOnUiThread
                if(loaded.values.all { it.isEmpty() }) { xtreamLogin(true); return@runOnUiThread }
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

    private fun xtreamLogin(auto: Boolean = false, m3u: Boolean = false, showEntry: Boolean = true, delivered: Array<String>? = null) {
        val saved = if (licenseValid()) savedLogin() else null
        if (auto && !m3u && saved?.optString(1) == "__M3U__") { xtreamLogin(true,true,showEntry=false); return }
        begin("Login", false)
        if (!licenseValid() || showEntry) {
            val logoId=resources.getIdentifier("premium_logo","drawable",packageName)
            if(logoId!=0) root.addView(ImageView(this).apply { setImageResource(logoId); scaleType=ImageView.ScaleType.FIT_CENTER; contentDescription="IVE PLAY PREMIUM" },LinearLayout.LayoutParams(-1,dp(100)))
            else root.addView(text("IVE PLAY PREMIUM",30f,true,Color.WHITE).apply { gravity=Gravity.CENTER })
            if (BuildConfig.LICENSE_PILOT_URL.isEmpty()) { root.addView(text("Servidor de ativação não configurado.",14f,false,muted)); return }
            val entryRoot = root
            val controller = IveActivationController(this,
                licensingClient(), orange) {
                allowed, deadline ->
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
        val outer = root
        val row = LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER; setPadding(dp(20),dp(8),dp(20),dp(8)) }
        outer.addView(row,LinearLayout.LayoutParams(-1,-2))
        val logoPanel=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER; setPadding(dp(12),0,dp(20),0) }
        row.addView(logoPanel,LinearLayout.LayoutParams(0,-2,1f))
        val logoId=resources.getIdentifier("premium_logo","drawable",packageName)
        if(logoId!=0) logoPanel.addView(ImageView(this).apply { setImageResource(logoId); scaleType=ImageView.ScaleType.FIT_CENTER; contentDescription="IVE PLAY PREMIUM" },LinearLayout.LayoutParams(-1,dp(150)))
        else logoPanel.addView(text("IVE PLAY PREMIUM",30f,true,Color.WHITE).apply { gravity=Gravity.CENTER })
        root=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER_HORIZONTAL; setPadding(dp(8),0,dp(8),0) }
        row.addView(root,LinearLayout.LayoutParams(0,-2,1.2f))
        root.addView(text("DADOS DE ACESSO",22f,true).apply { gravity=Gravity.CENTER },LinearLayout.LayoutParams(-1,dp(36)))
        val tabs = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        tabs.addView(proTile(if (!m3u) "● XTREAM CODES" else "XTREAM CODES",if (!m3u) orange else muted) { if (m3u) xtreamLogin(showEntry=false) },LinearLayout.LayoutParams(0,dp(38),1f).apply { rightMargin = dp(5) })
        tabs.addView(proTile(if (m3u) "● LISTA M3U" else "LISTA M3U",if (m3u) orange else muted) { if (!m3u) xtreamLogin(false,true,showEntry=false) },LinearLayout.LayoutParams(0,dp(38),1f))
        tabs.visibility = View.GONE
        root.addView(tabs)
        gap(4)
        val profile = field("Nome do perfil (opcional)").apply { visibility=View.GONE }
        val server = field(if (m3u) "URL da lista M3U" else "URL do servidor (HTTP ou HTTPS)")
        val user = field("Usuário")
        val pass = field("Senha",true)
        if (m3u) { user.visibility = View.GONE; pass.visibility = View.GONE }
        val options = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        val showPassword = CheckBox(this).apply { text = "Mostrar senha"; setTextColor(Color.WHITE); buttonTintList = ColorStateList.valueOf(orange); setOnCheckedChangeListener { _, checked -> pass.transformationMethod = if (checked) null else android.text.method.PasswordTransformationMethod.getInstance(); pass.setSelection(pass.text.length) } }
        val matching = saved?.let { (it.optString(1) == "__M3U__") == m3u } == true
        if (!m3u) options.addView(showPassword)
        root.addView(options)
        if (!addingList && matching && saved != null) { server.setText(saved.optString(0)); if (!m3u) { user.setText(saved.optString(1)); pass.setText(saved.optString(2)) } }
        profile.setText(getPreferences(MODE_PRIVATE).getString("profile_name",""))
        val status = text(if (m3u) "Acesso por lista M3U" else "Acesso por Xtream Codes", 14f, false, orange)
        root.addView(status)
        val progress = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { max = 3; progress = 0; visibility = View.GONE; progressTintList = ColorStateList.valueOf(orange) }
        root.addView(progress, LinearLayout.LayoutParams(-1, dp(6)))
        gap(10)
        var loading = false
        button("CONECTAR") {
            if (loading || !requireLicense()) return@button
            if (m3u) {
                val link = server.text.toString().trim()
                if (!validUrl(link)) { toast("Informe uma URL M3U HTTP ou HTTPS válida"); return@button }
                val profileName = profile.text.toString().trim()
                loading = true; progress.isIndeterminate = true; progress.visibility = View.VISIBLE
                status.text = "Carregando lista M3U..."
                thread {
                    try {
                        val loaded = parseM3u(download(link,15000,60000),link)
                        runOnUiThread {
                            loading = false; progress.visibility = View.GONE
                            if (!status.isAttachedToWindow || isDestroyed || isFinishing || !requireLicense()) return@runOnUiThread
                            if (loaded.isEmpty()) { status.text = "Nenhum conteúdo M3U válido encontrado."; return@runOnUiThread }
                            try { saveLogin(link,"__M3U__","") } catch (_: Exception) { toast("Não foi possível salvar o acesso neste aparelho.") }
                            getPreferences(MODE_PRIVATE).edit().putString("profile_name",profileName).apply()
                            catalogSession++; pendingKinds.clear(); retryingKinds.clear(); preparedCatalogs.clear(); catalogRevisions.clear()
                            apiBase = ""; streamBase = ""; streamCredentials = ""
                            items.clear(); items.addAll(loaded)
                            thread { saveSessionCatalog(link,"__M3U__","M3U",loaded) }
                            home()
                        }
                    } catch (_: Exception) { runOnUiThread { loading = false; progress.visibility = View.GONE; status.text = "Não foi possível carregar a lista M3U." } }
                }
                return@button
            }
            val host = server.text.toString().trim().trimEnd('/')
            val username = user.text.toString().trim()
            val password = pass.text.toString().trim()
            if (!validUrl(host) || username.isBlank() || password.isBlank()) {
                toast("Preencha servidor, usuário e senha"); return@button
            }
            val u = URLEncoder.encode(username, "UTF-8")
            val p = URLEncoder.encode(password, "UTF-8")
            val profileName = profile.text.toString().trim()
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
                        getPreferences(MODE_PRIVATE).edit().putString("profile_name",profileName).apply()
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
        enter.background = GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT,intArrayOf(0xFFFF0616.toInt(),0xFFB9000C.toInt())).apply { cornerRadius=dp(28).toFloat() }
        if (items.isNotEmpty()) button("VOLTAR", panel) { settings() }
        root.addView(text("TV por aplicativo • Utilize somente listas autorizadas.",11f,false,muted).apply { gravity = Gravity.CENTER })
        if (auto && matching) enter.post { if (enter.isAttachedToWindow) enter.performClick() }
    }

    private fun parseM3u(raw: String, base: String): List<MediaEntry> {
        val result = ArrayList<MediaEntry>()
        var meta = ""
        var groupOverride = ""
        val attributes = Regex("""([\w-]+)="([^"]*)"""")
        raw.lineSequence().forEach { value ->
            val line = value.trim().trimStart('\uFEFF')
            when {
                line.startsWith("#EXTINF:",true) -> { meta = line; groupOverride = "" }
                line.startsWith("#EXTGRP:",true) -> groupOverride = line.substringAfter(':').trim()
                line.isNotBlank() && !line.startsWith("#") && meta.isNotBlank() -> {
                    val url = try { URL(URL(base),line).toString() } catch (_: Exception) { "" }
                    if (validUrl(url)) {
                        val attrs = attributes.findAll(meta).associate { it.groupValues[1].lowercase() to it.groupValues[2] }
                        val name = meta.substringAfter(',',"").trim().ifBlank { attrs["tvg-name"] ?: "Conteúdo" }
                        val group = groupOverride.ifBlank { attrs["group-title"].orEmpty().ifBlank { "Outros" } }
                        val path = try { URL(url).path.lowercase() } catch (_: Exception) { "" }
                        val kind = when {
                            "/series/" in path || group.contains("série",true) || group.contains("series",true) -> "Séries"
                            "/movie/" in path || group.contains("filme",true) || group.contains("movie",true) || path.endsWith(".mp4") || path.endsWith(".mkv") -> "Filmes"
                            else -> "TV ao Vivo"
                        }
                        result.add(MediaEntry(name,url,group,kind,artwork=attrs["tvg-logo"].orEmpty()))
                    }
                    meta = ""; groupOverride = ""
                }
            }
        }
        return result.distinctBy { it.url }.sortedBy { channelSortKey(it.name) }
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
        for(page in listOf("Infantil","Esportes")) { preparedCatalogs.remove(page); catalogRevisions[page] = (catalogRevisions[page] ?: 0) + 1 }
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
                            invalidatePrepared(kind)
                            if (initial) {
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
            } catch (e: Exception) {
                val cause = (e as? java.util.concurrent.ExecutionException)?.cause ?: e
                val reason = when(cause) {
                    is java.net.SocketTimeoutException, is java.util.concurrent.TimeoutException -> "tempo limite"
                    is RedirectFailure -> "redirecionamento inválido"
                    is java.io.IOException -> cause.message?.takeIf { it.matches(Regex("HTTP [0-9]{3}")) } ?: "falha de leitura"
                    else -> "resposta inválida"
                }
                runOnUiThread {
                    if (catalogSession != session || isFinishing || isDestroyed) return@runOnUiThread
                    retryingKinds.remove(kind)
                    if (items.none { it.kind == kind }) pendingKinds.add(kind)
                    toast("$kind: atualização incompleta ($reason).")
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

    private fun filtered(page: String): List<MediaEntry> = filterEntries(page,items,parentalEnabled())

    private fun filterEntries(page: String, entries: List<MediaEntry>, parental: Boolean): List<MediaEntry> = (when (page) {
        "Início", "Buscar" -> entries
        "Favoritos" -> entries.filter { it.url.isNotBlank() && it.url in favorites }
        "Histórico" -> history.mapNotNull { key -> entries.find { it.url == key && key.isNotBlank() } }
        "Esportes" -> entries.filter { it.kind == "TV ao Vivo" && listOf("sport", "esport", "futebol", "football", "espn", "premiere", "combate", "ufc", "dazn").any { word -> word in it.group.lowercase() || word in it.name.lowercase() } }
        "Infantil" -> entries.filter { listOf("infantil", "kids", "desenho", "cartoon", "disney", "nickelodeon", "nick jr", "gloob", " discovery kids", "baby tv", "boomerang").any { word -> word in it.group.lowercase() || word in it.name.lowercase() } }
        else -> entries.filter { it.kind == page }
    }).let { if(parental) it.filterNot { entry -> restricted(entry) } else it }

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
        val generation = artworkGeneration
        artExecutor.execute {
            if (generation != artworkGeneration) return@execute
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

    private fun addSideNavigation(parent: LinearLayout, page: String) {
        parent.addView(ImageView(this).apply {
            setImageResource(R.drawable.premium_icon)
            scaleType = ImageView.ScaleType.FIT_CENTER
            contentDescription = "Início"
            isFocusable = true
            setOnClickListener { navigate("Início") }
        },LinearLayout.LayoutParams(-1,dp(42)))
        listOf("INÍCIO" to "Início","AO VIVO" to "TV ao Vivo","FILMES" to "Filmes","SÉRIES" to "Séries","ESPORTES" to "Esportes","KIDS" to "Infantil","JOGOS" to "Jogos","AJUSTES" to "Configurações").forEach { (label,destination) ->
            val tile = proTile(label,if(page == destination) orange else Color.rgb(43,55,59)) {
                if(page != destination) navigate(destination)
            }
            tile.textSize = 11f
            if(page == destination) tile.setTextColor(orange)
            parent.addView(tile,LinearLayout.LayoutParams(-1,dp(32)).apply { bottomMargin = dp(4) })
        }
    }

    private fun splitCatalog(page: String) {
        if (!requireLicense()) return
        begin(page, menu = false, fixedPanel = true)
        root.setPadding(dp(5), dp(2), dp(5), dp(3))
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
        searchRow.addView(categoryBackButton(),LinearLayout.LayoutParams(dp(42),dp(38)))
        premiumTopMenu(searchRow,page)
        search.textSize = 10f
        search.setPadding(dp(10), 0, dp(10), 0)
        search.minHeight = 0
        searchRow.addView(search, LinearLayout.LayoutParams(dp(135),dp(26)).apply { leftMargin=dp(8) })
        val brandId=resources.getIdentifier("premium_logo","drawable",packageName)
        if(brandId!=0) searchRow.addView(ImageView(this).apply { setImageResource(brandId); scaleType=ImageView.ScaleType.FIT_END; contentDescription="IVE PLAY PREMIUM" },LinearLayout.LayoutParams(dp(90),dp(29)))
        if(page == "Esportes") searchRow.addView(proTile("PROGRAMAÇÃO",orange) { sportsGuide() },LinearLayout.LayoutParams(dp(105),dp(32)))
        root.addView(searchRow, LinearLayout.LayoutParams(-1, dp(40)).apply { bottomMargin = dp(2) })
        val columns = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        root.addView(columns, LinearLayout.LayoutParams(-1, 0, 1f))
        fun pane(weight: Float): LinearLayout {
            val content = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(3),dp(2),dp(3),dp(2)) }
            val scroll = ScrollView(this).apply {
                addView(content, android.widget.FrameLayout.LayoutParams(-1, -2))
                isFillViewport = true
                isVerticalScrollBarEnabled = true
                isScrollbarFadingEnabled = false
                overScrollMode = View.OVER_SCROLL_IF_CONTENT_SCROLLS
            }
            if(columns.childCount>0) columns.addView(View(this).apply { setBackgroundColor(0x60FFFFFF) },LinearLayout.LayoutParams(dp(1),-1))
            columns.addView(scroll, LinearLayout.LayoutParams(0,-1,weight))
            return content
        }
        val gridMode = page in listOf("Filmes","Séries","Infantil")
        val groups = pane(if(gridMode) 1.05f else 0.95f)
        val titles = pane(if(gridMode) 3.95f else 1.10f)
        val preview = if(gridMode) LinearLayout(this).apply { orientation = LinearLayout.VERTICAL } else pane(2.95f)
        fun revealPreview() {
            if(gridMode && preview.parent == null) {
                val scroll = ScrollView(this).apply { isFillViewport = true; addView(preview) }
                columns.addView(scroll,LinearLayout.LayoutParams(0,-1,2.3f))
            }
        }
        var source = emptyList<MediaEntry>()
        var indexed = emptyList<Triple<MediaEntry,String,String>>()
        var groupNames = emptyList<String>()
        val screenRoot = root
        var filterVersion = 0
        var selected: String? = null
        var request = 0
        var limit = if(page=="Filmes") 24 else if(gridMode) 20 else 40
        var groupLimit = 48
        var renderedCount = 0
        var groupCounts = emptyMap<String,Int>()
        fun cell(parent: LinearLayout, label: String, active: Boolean = false, action: () -> Unit) {
            parent.addView(text(label,10.5f,false,if(active) orange else Color.WHITE).apply {
                maxLines=1; ellipsize=android.text.TextUtils.TruncateAt.END
                gravity=Gravity.CENTER_VERTICAL
                setPadding(dp(5),dp(2),dp(5),dp(2))
                background = android.graphics.drawable.StateListDrawable().apply { addState(intArrayOf(android.R.attr.state_focused), shape(Color.argb(160,90,20,25),5,Color.WHITE)); addState(intArrayOf(),shape(if(active) Color.argb(85,100,15,20) else Color.TRANSPARENT,3)) }
                isFocusable = true
                setOnClickListener { action() }
            }, LinearLayout.LayoutParams(-1,dp(24)).apply { bottomMargin = dp(1) })
        }
        fun start(entry: MediaEntry) {
            if(blocked(entry)) { toast("Conteúdo bloqueado pelo controle parental"); return }
            player?.release(); player = null
            preview.removeAllViews()
            val view = PlayerView(this).apply { useController = true; controllerShowTimeoutMs = 4000 }
            preview.addView(view, LinearLayout.LayoutParams(-1,dp(180)))
            view.post { if (view.isAttachedToWindow && view.width > 0) { view.layoutParams = view.layoutParams.apply { this.height = view.width * 9 / 16 } } }
            preview.addView(text(entry.name,13f,true,Color.WHITE).apply { setPadding(0,dp(3),0,dp(3)) })
            try {
                player = compatiblePlayer(view, entry)
                previewEntryUrl = entry.url
                history.remove(entry.url); history.add(0,entry.url)
                while(history.size > 100) history.removeAt(history.lastIndex)
                getPreferences(MODE_PRIVATE).edit().putString("history",history.joinToString("\n")).apply()
            } catch (_: Exception) { toast("Não foi possível reproduzir") }
            if (entry.description.isNotBlank()) preview.addView(text(entry.description,13f,false,muted))
            val controls=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL }
            preview.addView(controls)
            controls.addView(proTile("Tela cheia",orange) { play(entry) }.apply { textSize=10f },LinearLayout.LayoutParams(0,dp(26),1f))
            controls.addView(proTile(if(entry.url in favorites) "★ Favorito" else "☆ Favoritar",orange) {
                if (!favorites.add(entry.url)) favorites.remove(entry.url)
                getPreferences(MODE_PRIVATE).edit().putStringSet("favorites",favorites.toSet()).apply()
                toast("Favoritos atualizados")
            }.apply { textSize=10f },LinearLayout.LayoutParams(0,dp(26),1f))
            channelGuide(entry,preview)
        }
        fun choose(entry: MediaEntry) {
            episodeQueue=emptyList(); episodeStarter=null
            if(blocked(entry)) { toast("Conteúdo bloqueado pelo controle parental"); return }
            if(gridMode && entry.url.isNotBlank()) { revealPreview(); start(entry); play(entry); return }
            revealPreview()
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

            if (!append) titles.addView(text(if (page in listOf("TV ao Vivo", "Esportes")) "Canais (${results.size})" else "${selected ?: "Tudo"} (${results.size})",11f,false,Color.WHITE))
            var gridRow: LinearLayout? = null
            results.drop(renderedCount).take(visibleLimit - renderedCount).forEachIndexed { i, entry ->
                val banner = LinearLayout(this).apply {
                    orientation = if(gridMode) LinearLayout.VERTICAL else LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    setPadding(dp(2),dp(1),dp(2),dp(1))
                    background = android.graphics.drawable.StateListDrawable().apply {
                        addState(intArrayOf(android.R.attr.state_focused),shape(Color.argb(175,90,20,25),5,orange))
                        addState(intArrayOf(),shape(if(gridMode) Color.argb(160,38,36,39) else Color.TRANSPARENT,4))
                    }
                    isFocusable = true
                    setOnClickListener { choose(entry) }
                }
                if (validUrl(entry.artwork)) {
                    if(gridMode) artwork(entry,banner,if(page=="Filmes") 88 else 108) else {
                        val iconBox=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER }
                        banner.addView(iconBox,LinearLayout.LayoutParams(dp(25),dp(23)).apply { rightMargin=dp(3) })
                        artwork(entry,iconBox,23)
                    }
                }
                else if(gridMode) banner.addView(text("▶",28f,true,orange).apply { gravity = Gravity.CENTER },LinearLayout.LayoutParams(-1,dp(if(page=="Filmes") 88 else 108)))
                banner.addView(text(entry.name,10f,false).apply { maxLines = 1; ellipsize=android.text.TextUtils.TruncateAt.END; setPadding(0,dp(1),0,dp(1)) })
                if(gridMode) {
                    if(i % (if(page=="Filmes") 8 else 5) == 0) {
                        gridRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; weightSum = if(page=="Filmes") 8f else 5f }
                        titles.addView(gridRow,LinearLayout.LayoutParams(-1,-2))
                    }
                    gridRow?.addView(banner,LinearLayout.LayoutParams(0,dp(if(page=="Filmes") 108 else 128),1f).apply { rightMargin = dp(4); bottomMargin = dp(3) })
                } else titles.addView(banner,LinearLayout.LayoutParams(-1,dp(25)).apply { bottomMargin = dp(1) })
            }
            renderedCount = minOf(visibleLimit, results.size)
            if(results.size > visibleLimit) cell(titles,"Mostrar mais") { limit += if(page=="Filmes") 24 else if(page=="Filmes") 24 else if(gridMode) 20 else 40; renderTitles(true) }
            }
            if (group == null && q.isBlank()) showResults(source)
            else {
                val snapshot = indexed
                thread {
                    val results = snapshot.asSequence().filter { (group == null || it.first.group == group) && (it.second.contains(q) || it.third.contains(q)) }.map { it.first }.toList()
                    runOnUiThread { showResults(results) }
                }
            }
        }
        fun renderGroups() {
            groups.removeAllViews()
            if(gridMode) groups.addView(premiumLineIcon(if(page=="Filmes") "▤" else "▷"),LinearLayout.LayoutParams(-1,dp(52)))
            groups.addView(text("Categorias",11f,false,Color.WHITE))
            cell(groups,"Todos (${source.size})",selected == null) { selected = null; limit = if(page=="Filmes") 24 else if(gridMode) 20 else 40; renderGroups(); renderTitles() }
            if(page == "Infantil") groups.addView(text("Conteúdo infantil identificado pelas categorias da fonte. Confira a classificação indicativa.",11f,false,muted))
            groupNames.take(groupLimit).forEach { group ->
                val label = if (group.isNotBlank() && group.all(Char::isDigit)) "Categoria $group" else group.ifBlank { "Outros" }
                cell(groups,"$label (${groupCounts[group] ?: 0})",selected == group) { selected = group; limit = if(page=="Filmes") 24 else if(gridMode) 20 else 40; renderGroups(); renderTitles() }
            }
            if(groupNames.size > groupLimit) cell(groups,"Mais categorias") { groupLimit += 32; renderGroups() }
        }
        if(!gridMode) {
            preview.addView(text("▶",34f,true,muted).apply { gravity=Gravity.CENTER; background=shape(Color.BLACK,5) },LinearLayout.LayoutParams(-1,dp(160)))
            preview.addView(text("Selecione um canal",15f,true))
        }
        search.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) { limit = if(page=="Filmes") 24 else if(gridMode) 20 else 40; renderTitles() }
            override fun afterTextChanged(s: Editable?) {}
        })
        if (waiting) return
        val isVod = page == "Filmes" || page == "Séries"
        val revision = catalogRevisions[page] ?: 0
        val session = catalogSession
        fun applyPrepared(data: PreparedCatalog) {
            if (root !== screenRoot || isDestroyed) return
            source = data.entries; indexed = data.index; groupNames = data.groups; groupCounts=source.groupingBy { it.group }.eachCount()
            renderGroups(); renderTitles()
        }
        val parental = parentalEnabled()
        val existing = if (!parental) preparedCatalogs[page] else null
        if (existing != null) {
            titles.postOnAnimation { applyPrepared(existing) }
        } else {
            val snapshot = items.toList()
            run {
                titles.addView(text("Carregando...",16f,true,orange))
                thread {
                    val prepared = prepareCatalog(filterEntries(page,snapshot,parental))
                    runOnUiThread {
                        if (catalogSession != session || isDestroyed || (catalogRevisions[page] ?: 0) != revision) return@runOnUiThread
                        if(parental != parentalEnabled()) return@runOnUiThread
                        if(!parental) preparedCatalogs[page] = prepared
                        applyPrepared(prepared)
                    }
                }
            }
        }
    }

    private data class MatchCard(val home:String,val away:String,val league:String,val time:Long,val channel:String,val homeLogo:String="",val awayLogo:String="")
    private fun sportsGuide() {
        begin("Agenda esportiva",false)
        root.setPadding(dp(12),dp(5),dp(12),dp(8))
        val bar=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL }
        bar.addView(proTile("← Início",orange) { home() },LinearLayout.LayoutParams(dp(76),dp(30)))
        val date=text("",19f,true).apply { gravity=Gravity.CENTER }
        bar.addView(date,LinearLayout.LayoutParams(0,dp(32),1f))
        bar.addView(proTile("Canais",orange) { splitCatalog("Esportes") },LinearLayout.LayoutParams(dp(82),dp(30)))
        root.addView(bar)
        val controls=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL }
        root.addView(controls)
        val status=text("",11f,false,muted).apply { gravity=Gravity.CENTER }
        root.addView(status)
        val board=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL }
        root.addView(board)
        val screen=root
        val session=catalogSession
        var day=0
        var pageIndex=0
        var version=0
        var matches=emptyList<MatchCard>()
        val zone=java.util.TimeZone.getTimeZone("America/Sao_Paulo")
        fun render() {
            board.removeAllViews()
            val visible=matches.drop(pageIndex*8).take(8)
            if(visible.isEmpty()) {
                board.addView(premiumLineIcon("⚽"),LinearLayout.LayoutParams(-1,dp(80)))
                board.addView(text("Nenhum confronto disponível",16f,true).apply { gravity=Gravity.CENTER })
                board.addView(text("A programação depende dos dados da fonte. Consulte os canais esportivos.",12f,false,muted).apply { gravity=Gravity.CENTER })
            }
            visible.chunked(4).forEach { batch ->
                val row=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL }
                batch.forEach { match ->
                    val card=LinearLayout(this).apply {
                        orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER
                        setPadding(dp(4),dp(5),dp(4),dp(5))
                        background=GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,intArrayOf(0xFF176E9A.toInt(),0xFF123F7D.toInt(),0xFF102A52.toInt())).apply { cornerRadius=dp(10).toFloat(); setStroke(dp(1),0xFF4296BD.toInt()) }
                    }
                    val teams=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL }
                    fun team(name:String,logo:String):LinearLayout=LinearLayout(this).apply {
                        orientation=LinearLayout.VERTICAL; gravity=Gravity.CENTER
                        if(logo.startsWith("https://")) artwork(MediaEntry(name,"","","TV ao Vivo",artwork=logo),this,42)
                        else addView(text("⚽",24f,true).apply { gravity=Gravity.CENTER },LinearLayout.LayoutParams(-1,dp(42)))
                        addView(text(name,10f,true).apply { gravity=Gravity.CENTER; maxLines=2 })
                    }
                    teams.addView(team(match.home,match.homeLogo),LinearLayout.LayoutParams(0,-2,1f))
                    teams.addView(text("X",13f,true),LinearLayout.LayoutParams(dp(15),-2))
                    teams.addView(team(match.away,match.awayLogo),LinearLayout.LayoutParams(0,-2,1f))
                    card.addView(teams)
                    card.addView(text(match.league.ifBlank { "Futebol" },10f,false).apply { gravity=Gravity.CENTER; maxLines=1 })
                    val hour=java.text.SimpleDateFormat("HH:mm",java.util.Locale("pt","BR")).apply { timeZone=zone }.format(java.util.Date(match.time*1000))
                    card.addView(text(hour,23f,true).apply { gravity=Gravity.CENTER })
                    card.addView(text(match.channel.ifBlank { "Transmissão não informada" },9f,false).apply { gravity=Gravity.CENTER; maxLines=2 })
                    row.addView(card,LinearLayout.LayoutParams(0,dp(132),1f).apply { setMargins(dp(3),dp(3),dp(3),dp(3)) })
                }
                repeat(4-batch.size) { row.addView(View(this),LinearLayout.LayoutParams(0,1,1f)) }
                board.addView(row)
            }
            if(matches.size>8) {
                val pager=LinearLayout(this).apply { gravity=Gravity.CENTER; orientation=LinearLayout.HORIZONTAL }
                pager.addView(proTile("Anterior",orange) { if(pageIndex>0) { pageIndex--; render() } },LinearLayout.LayoutParams(dp(95),dp(28)))
                pager.addView(text("  ${pageIndex+1} / ${(matches.size+7)/8}  ",12f,true))
                pager.addView(proTile("Próximo",orange) { if((pageIndex+1)*8<matches.size) { pageIndex++; render() } },LinearLayout.LayoutParams(dp(95),dp(28)))
                board.addView(pager)
            }
        }
        fun load() {
            val token=++version
            pageIndex=0; matches=emptyList(); board.removeAllViews()
            val start=java.util.Calendar.getInstance(zone).apply { add(java.util.Calendar.DATE,day); set(java.util.Calendar.HOUR_OF_DAY,0); set(java.util.Calendar.MINUTE,0); set(java.util.Calendar.SECOND,0); set(java.util.Calendar.MILLISECOND,0) }
            val from=start.timeInMillis/1000
            val to=(start.clone() as java.util.Calendar).apply { add(java.util.Calendar.DATE,1) }.timeInMillis/1000
            date.text=java.text.SimpleDateFormat("dd/MM/yyyy",java.util.Locale("pt","BR")).apply { timeZone=zone }.format(start.time)
            status.text="Consultando confrontos • horário de Brasília"
            val api=apiBase
            val channels=filtered("Esportes").filter { !restricted(it) && it.streamId.isNotBlank() }.distinctBy { it.name.replace(Regex("(?i)\\s+(FHD|HD|SD|H265|4K)$"),"").lowercase() }.take(16)
            bannerExecutor.execute {
                val result=mutableListOf<MatchCard>()
                val versus=Regex("(?i)\\s+(?:x|×|vs\\.?)\\s+")
                if(api.isNotBlank()) for(channel in channels) {
                    if(Thread.currentThread().isInterrupted) break
                    try {
                        val list=org.json.JSONObject(download("$api&action=get_short_epg&stream_id=${URLEncoder.encode(channel.streamId,"UTF-8")}&limit=40",3000,4000)).optJSONArray("epg_listings") ?: JSONArray()
                        for(n in 0 until list.length()) {
                            val event=list.optJSONObject(n) ?: continue
                            val t=event.optString("start_timestamp").toLongOrNull() ?: continue
                            if(t !in from until to) continue
                            val raw=event.optString("title")
                            val title=try { String(android.util.Base64.decode(raw,android.util.Base64.DEFAULT),Charsets.UTF_8).takeIf { it.isNotBlank() && !it.contains('�') && it.none { c->c.isISOControl() } } ?: raw } catch(_:Exception) { raw }
                            if(adultLabelPattern.containsMatchIn(title.lowercase(java.util.Locale.ROOT))) continue
                            val sides=title.split(versus,limit=2)
                            if(sides.size==2 && sides.all { it.isNotBlank() && it.length<=100 }) result.add(MatchCard(sides[0].trim(),sides[1].trim(),"",t,channel.name))
                        }
                    } catch(_:Exception) {}
                }
                runOnUiThread {
                    if(!isDestroyed && root===screen && session==catalogSession && token==version) {
                        matches=result.sortedBy { it.time }.distinctBy { Triple(it.home.lowercase(),it.away.lowercase(),it.time) }
                        status.text=if(matches.isEmpty()) "Fonte sem confrontos informados para esta data" else "Programação fornecida pelos canais • horário de Brasília"
                        render()
                    }
                }
            }
        }
        listOf("Ontem" to -1,"Hoje" to 0,"Amanhã" to 1).forEach { (label,value) ->
            controls.addView(proTile(label,orange) { day=value; load() },LinearLayout.LayoutParams(0,dp(28),1f).apply { rightMargin=dp(3) })
        }
        controls.addView(proTile("Atualizar",orange) { load() },LinearLayout.LayoutParams(0,dp(28),1f))
        load()
    }

    private fun sportsChannelGuide() {
        begin("Esportes")
        root.addView(text("AGENDA ESPORTIVA",22f,true,Color.WHITE))
        root.addView(text("Eventos e horários fornecidos pelos canais da sua lista.",13f,false,muted))
        val search = field("Buscar canal esportivo")
        root.removeView(search)
        val toolbar=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL }
        toolbar.addView(search,LinearLayout.LayoutParams(0,dp(36),1f))
        toolbar.addView(proTile("CANAIS ESPORTIVOS",orange) { splitCatalog("Esportes") },LinearLayout.LayoutParams(dp(170),dp(36)).apply { leftMargin=dp(8) })
        root.addView(toolbar)
        gap(5)
        val filters = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        root.addView(filters)
        val content = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(content)
        var channels = emptyList<MediaEntry>()
        var day = 0
        var count = 6
        var generation = 0
        val screen = root
        val session = catalogSession
        fun render() {
            val version = ++generation
            content.removeAllViews()
            val found = channels.filter { it.name.contains(search.text.toString(),true) || it.group.contains(search.text.toString(),true) }
            val api = apiBase
            val startDay = java.util.Calendar.getInstance().apply { set(java.util.Calendar.HOUR_OF_DAY,0); set(java.util.Calendar.MINUTE,0); set(java.util.Calendar.SECOND,0); set(java.util.Calendar.MILLISECOND,0); add(java.util.Calendar.DATE,day) }
            val startSeconds = startDay.timeInMillis/1000
            val endSeconds = (startDay.clone() as java.util.Calendar).apply { add(java.util.Calendar.DATE,1) }.timeInMillis/1000
            if(found.isEmpty()) content.addView(text("Nenhum canal esportivo disponível.",14f,false,muted))
            found.take(count).chunked(2).forEach { batch ->
                val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
                batch.forEach { entry ->
                    val card = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(10),dp(8),dp(10),dp(8)); background = shape(Color.argb(115,76,71,76),7) }
                    val titleRow=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL; gravity=Gravity.CENTER_VERTICAL }
                    if(validUrl(entry.artwork)) {
                        val logo=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL }
                        titleRow.addView(logo,LinearLayout.LayoutParams(dp(46),dp(42)).apply { rightMargin=dp(7) })
                        artwork(entry,logo,42)
                    }
                    titleRow.addView(text(entry.name,15f,true,Color.WHITE),LinearLayout.LayoutParams(0,-2,1f))
                    card.addView(titleRow)
                    val guide = text(if(api.isBlank() || entry.streamId.isBlank()) "Fonte sem guia esportivo disponível." else "Consultando programação...",12f,false,muted)
                    card.addView(guide)
                    card.addView(proTile("▶ ASSISTIR CANAL",orange) { play(entry) },LinearLayout.LayoutParams(-1,dp(36)))
                    row.addView(card,LinearLayout.LayoutParams(0,-2,1f).apply { rightMargin = dp(6); bottomMargin = dp(6) })
                    if(api.isNotBlank() && entry.streamId.isNotBlank()) epgExecutor.execute {
                        if(version != generation || session != catalogSession) return@execute
                        val lines = try {
                            val data = org.json.JSONObject(download("$api&action=get_short_epg&stream_id=${URLEncoder.encode(entry.streamId,"UTF-8")}&limit=30",6000,8000))
                            val list = data.optJSONArray("epg_listings") ?: JSONArray()
                            val formatter = java.text.SimpleDateFormat("HH:mm",java.util.Locale.getDefault())
                            val now = System.currentTimeMillis()/1000
                            (0 until list.length()).mapNotNull { index ->
                                val event = list.optJSONObject(index) ?: return@mapNotNull null
                                val start = event.optString("start_timestamp").toLongOrNull() ?: return@mapNotNull null
                                val end = event.optString("stop_timestamp").toLongOrNull() ?: start
                                if(start >= endSeconds || end <= startSeconds) return@mapNotNull null
                                val raw = event.optString("title")
                                val title = try { String(android.util.Base64.decode(raw,android.util.Base64.DEFAULT),Charsets.UTF_8).takeIf { it.isNotBlank() && !it.contains('\uFFFD') && it.none { c -> c.isISOControl() } } ?: raw } catch (_: Exception) { raw }
                                (if(now in start until end) "AGORA • " else "") + formatter.format(java.util.Date(start*1000)) + "  " + title
                            }.take(6).joinToString("\n").ifBlank { "Sem eventos informados para esta data." }
                        } catch (_: Exception) { "Programação indisponível no momento." }
                        runOnUiThread { if(root === screen && session == catalogSession && version == generation && guide.isAttachedToWindow) guide.text = lines }
                    }
                }
                if(batch.size == 1) row.addView(View(this),LinearLayout.LayoutParams(0,1,1f))
                content.addView(row)
            }
            if(found.size > count) content.addView(proTile("MOSTRAR MAIS CANAIS",orange) { count += 6; render() },LinearLayout.LayoutParams(-1,dp(40)))
        }
        val dateButtons=mutableListOf<Pair<Int,TextView>>()
        listOf("ONTEM" to -1,"HOJE" to 0,"AMANHÃ" to 1).forEach { (label,value) ->
            val tab=proTile(label,orange) { day = value; count = 6; dateButtons.forEach { (d,b) -> b.setTextColor(if(d==day) orange else Color.WHITE) }; render() }
            tab.setTextColor(if(value==day) orange else Color.WHITE)
            dateButtons.add(value to tab)
            filters.addView(tab,LinearLayout.LayoutParams(0,dp(36),1f).apply { rightMargin = dp(5) })
        }
        search.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?,start: Int,count: Int,after: Int) {}
            override fun onTextChanged(s: CharSequence?,start: Int,before: Int,count: Int) { render() }
            override fun afterTextChanged(s: Editable?) {}
        })
        content.addView(text("Carregando canais esportivos...",14f,false,muted))
        val snapshot = items.toList()
        val parental = parentalEnabled()
        thread {
            val available = filterEntries("Esportes",snapshot,parental)
            runOnUiThread { if(root === screen && session == catalogSession && !isDestroyed && parental == parentalEnabled()) { channels = available; render() } }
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
        val prefs = getPreferences(MODE_PRIVATE)
        view.resizeMode = if (fullScreenPlayback) androidx.media3.ui.AspectRatioFrameLayout.RESIZE_MODE_FIT else prefs.getInt("player_resize",0)
        view.keepScreenOn = prefs.getBoolean("player_keep_screen",true)
        view.isFocusable = true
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
        engine.playWhenReady = prefs.getBoolean("player_autoplay",true)
        handler.postDelayed(checkVideo, 20000L)
        return engine
    }

    private fun channelGuide(entry: MediaEntry, parent: LinearLayout) {
        if(entry.kind != "TV ao Vivo") return
        parent.addView(text("PROGRAMAÇÃO DO CANAL",14f,true,orange))
        val guide = text("Consultando programação...",12f,false,muted)
        parent.addView(guide)
        val api = apiBase
        val session = catalogSession
        if(api.isBlank() || entry.streamId.isBlank()) { guide.text = "Programação não fornecida por esta fonte."; return }
        epgExecutor.execute {
            try {
                val data = org.json.JSONObject(download("$api&action=get_short_epg&stream_id=${URLEncoder.encode(entry.streamId,"UTF-8")}&limit=8",6000,8000))
                val list = data.optJSONArray("epg_listings") ?: JSONArray()
                fun decode(value: String): String = try {
                    val decoded = String(android.util.Base64.decode(value,android.util.Base64.DEFAULT),Charsets.UTF_8)
                    if(decoded.isNotBlank() && !decoded.contains('\uFFFD') && decoded.none { it.isISOControl() && it != '\n' }) decoded else value
                } catch (_: Exception) { value }
                val now = System.currentTimeMillis()/1000
                val formatter = java.text.SimpleDateFormat("HH:mm",java.util.Locale.getDefault())
                val lines = mutableListOf<String>()
                for(i in 0 until list.length()) {
                    val item = list.optJSONObject(i) ?: continue
                    val start = item.optString("start_timestamp").toLongOrNull() ?: 0L
                    val end = item.optString("stop_timestamp").toLongOrNull() ?: 0L
                    if(end > 0 && end <= now) continue
                    val title = decode(item.optString("title")).ifBlank { "Programa sem título" }
                    val time = if(start > 0) formatter.format(java.util.Date(start*1000)) else item.optString("start")
                    val current = start > 0 && end > start && now in start until end
                    val progress = if(current) "  •  " + ((now-start)*100/(end-start)).toInt() + "%" else ""
                    lines.add((if(current) "AGORA  " else "") + time + "  " + title + progress)
                }
                runOnUiThread {
                    if(session == catalogSession && guide.isAttachedToWindow && !isDestroyed) guide.text = lines.joinToString("\n\n").ifBlank { "Nenhuma programação disponível." }
                }
            } catch (_: Exception) { runOnUiThread { if(guide.isAttachedToWindow && session == catalogSession && !isDestroyed) guide.text = "Programação indisponível no momento." } }
        }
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
        if(blocked(entry)) { toast("Conteúdo bloqueado pelo controle parental"); return }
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
        activationController?.let { it.onHostResume(); it.resumeStream(); return }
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

    override fun onDestroy() { licenseGeneration++; licenseHandler.removeCallbacks(licenseWatch); licenseWorker.shutdownNow(); activationController?.close(); activationController=null; bannerExecutor.shutdownNow(); epgExecutor.shutdownNow(); artExecutor.shutdownNow(); artCache.evictAll(); player?.release(); player = null; super.onDestroy() }
    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (!licenseValid()) { super.onBackPressed(); return }
        if(fullscreenLayer!=null) { exitFullScreen(); return }
        if(fullScreenPlayback) { fullScreenPlayback=false; immersivePlayback(false); return }
        if(currentPage!="Início") home() else super.onBackPressed()
    }
}
