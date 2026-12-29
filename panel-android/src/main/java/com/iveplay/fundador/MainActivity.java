package com.iveplay.fundador;

import android.app.Activity;
import android.os.Bundle;
import android.graphics.Color;
import android.net.Uri;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceError;
import android.webkit.SslErrorHandler;
import android.net.http.SslError;
import android.webkit.CookieManager;
import android.webkit.WebSettings;
import android.widget.LinearLayout;
import android.widget.Button;
import android.widget.TextView;
import android.widget.FrameLayout;
import android.widget.VideoView;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.ViewGroup;

public final class MainActivity extends Activity {
    private static final String HOST = "iveplay-painel-homologacao.onrender.com";
    private static final String URL = "https://" + HOST + "/admin?panel=super_admin";
    private android.webkit.WebMessagePort bridge;
    private boolean foreground;
    private boolean canTalk(){
        if(bridge==null||web==null||web.getUrl()==null)return false;
        Uri uri=Uri.parse(web.getUrl());
        return allowed(uri)&&"/admin".equals(uri.getPath());
    }
    private void detach(){
        android.webkit.WebMessagePort previous=bridge;
        bridge=null;
        if(previous!=null)try{previous.close();}catch(IllegalStateException alreadyClosed){}
    }
    private void report(String kind,String id){
        if(!canTalk())return;
        try{
            org.json.JSONObject data=new org.json.JSONObject();
            data.put("kind",kind).put("id",id).put("device",Alerts.device(this))
                .put("allowed",Alerts.allowed(this)).put("running",WatchService.running);
            bridge.postMessage(new android.webkit.WebMessage(data.toString()));
        }catch(Exception ignored){}
    }
    private void attach(){
        detach();
        android.webkit.WebMessagePort[] ports=web.createWebMessageChannel();
        bridge=ports[0];
        bridge.setWebMessageCallback(new android.webkit.WebMessagePort.WebMessageCallback(){
            @Override public void onMessage(android.webkit.WebMessagePort sender,android.webkit.WebMessage msg){
                if(sender!=bridge||!canTalk())return;
                String op=msg.getData();
                if(op==null||op.length()>60)return;
                try{
                    if(op.equals("status")) report("status","");
                    else if(op.equals("unpaired"))Alerts.stop(MainActivity.this);
                    else if(op.equals("paired")&&Alerts.allowed(MainActivity.this)){
                        Alerts.schedule(MainActivity.this);
                        Alerts.check(MainActivity.this,null,null);
                    }
                    else if(op.startsWith("check:")&&op.substring(6).matches("[0-9a-f]{32}")){
                        String id=op.substring(6);
                        Alerts.check(MainActivity.this,id,ok->runOnUiThread(()->{
                            if(sender==bridge)report(ok?"shown":"error",id);
                        }));
                    }
                    else if(foreground&&op.equals("permission")){
                        if(android.os.Build.VERSION.SDK_INT>=33&&checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                                !=android.content.pm.PackageManager.PERMISSION_GRANTED){
                            requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS},14);
                        }else report("permission","");
                    }
                    else if(foreground&&op.equals("settings")){
                        android.content.Intent i=new android.content.Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                            Uri.parse("package:"+getPackageName()));
                        if(android.os.Build.VERSION.SDK_INT>=26){
                            i=new android.content.Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                                .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE,getPackageName());
                        }
                        startActivity(i);
                    }
                    else if(foreground&&(op.equals("start")||op.equals("pause"))&&Alerts.paired(MainActivity.this)){
                        android.content.Intent i=new android.content.Intent(MainActivity.this,WatchService.class);
                        if(op.equals("pause"))stopService(i);
                        else if(Alerts.allowed(MainActivity.this)){
                            if(android.os.Build.VERSION.SDK_INT>=26)startForegroundService(i);else startService(i);
                        }
                        launchHandler.postDelayed(()->report("watch",""),750);
                    }
                }catch(RuntimeException failed){report("error","");}
            }
        });
        web.postWebMessage(new android.webkit.WebMessage("iveplay.alerts.v1",new android.webkit.WebMessagePort[]{ports[1]}),
            Uri.parse("https://"+HOST));
    }
    @Override public void onRequestPermissionsResult(int request,String[] permissions,int[] results){
        super.onRequestPermissionsResult(request,permissions,results);
        if(request==14)report("permission","");
    }
    @Override protected void onResume(){super.onResume();foreground=true;startIfReady();report("status","");scheduleRecovery();markStableLater();}
    private WebView web;
    private LinearLayout root, error;
    private FrameLayout stage;
    private VideoView intro;
    private final Handler launchHandler = new Handler(Looper.getMainLooper());
    private boolean introFinished, pageReady;
    private final Runnable introTimeout = () -> finishIntro();
    private FrameLayout loading;
    private String reason="";
    private final Runnable loadTimeout=()->{if(web!=null&&!pageReady)showError();};
    private void clearLoading(){
        launchHandler.removeCallbacks(loadTimeout);
        if(loading!=null){stage.removeView(loading);loading=null;}
    }
    private void revealPanel() {
        if(web==null||!introFinished||(!pageReady&&error==null))return;
        clearLoading();
        root.setVisibility(android.view.View.VISIBLE);
        if(error==null){web.setFocusableInTouchMode(true);web.requestFocus();}
    }
    void finishIntro() {
        if(introFinished||isFinishing()||isDestroyed())return;
        introFinished=true;
        launchHandler.removeCallbacks(introTimeout);
        if(intro!=null){
            VideoView finished=intro;intro=null;
            finished.setOnPreparedListener(null);finished.setOnCompletionListener(null);
            finished.setOnErrorListener(null);
            try{finished.stopPlayback();}catch(IllegalStateException ignored){}
            stage.removeView(finished);
        }
        startIfReady();
    }
    private void startIfReady(){
        if(foreground&&introFinished&&web==null&&recovery==null&&!isFinishing()&&!isDestroyed())openPanel();
    }
    private void openPanel(){
        try{
            createPanel();
            loadPanel();
        }catch(RuntimeException unavailable){
            clearLoading();
            WebView failed=web;web=null;
            if(failed!=null){root.removeView(failed);failed.destroy();}
            reason="W3";
            offerRecovery();
        }
    }
    private void showLogo(){
        if(loading!=null)return;
        loading=new FrameLayout(this);
        loading.setBackgroundColor(0xff100f12);
        loading.setClickable(true);
        loading.setImportantForAccessibility(android.view.View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        android.widget.ImageView logo=new android.widget.ImageView(this);
        logo.setImageResource(R.mipmap.founder_launcher);
        logo.setScaleType(android.widget.ImageView.ScaleType.FIT_CENTER);
        int size=Math.round(92*getResources().getDisplayMetrics().density);
        loading.addView(logo,new FrameLayout.LayoutParams(size,size,Gravity.CENTER));
        stage.addView(loading,new FrameLayout.LayoutParams(-1,-1));
    }
    private void loadPanel(){
        launchHandler.removeCallbacks(loadTimeout);
        root.setVisibility(android.view.View.VISIBLE);
        pageReady=false;
        showLogo();
        launchHandler.postDelayed(loadTimeout,25000);
        web.loadUrl(URL);
    }
    static String exitCode(boolean crashed){return crashed?"W1":"W2";}
    private boolean allowed(Uri uri) {
        return "https".equals(uri.getScheme()) && HOST.equals(uri.getHost())
            && (uri.getPort() == -1 || uri.getPort() == 443) && uri.getUserInfo() == null;
    }
    private boolean handleNavigation(Uri uri) {
        if (uri.toString().equals(URL + "&authorize=phone") ||
                uri.toString().equals("https://www.asaas.com/login")) {
            android.content.Intent intent = new android.content.Intent(android.content.Intent.ACTION_VIEW, uri);
            intent.setPackage("com.android.chrome");
            intent.putExtra(android.provider.Browser.EXTRA_APPLICATION_ID, getPackageName());
            try { startActivity(intent); }
            catch (android.content.ActivityNotFoundException ignored) {
                android.widget.Toast.makeText(this, "Abra o endereço no Chrome.", android.widget.Toast.LENGTH_LONG).show();
            }
            return true;
        }
        if (allowed(uri)) return false;
        if ("https".equals(uri.getScheme()) && "wa.me".equalsIgnoreCase(uri.getHost())
                && uri.getUserInfo() == null && (uri.getPort() == -1 || uri.getPort() == 443)) {
            try {
                startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW, uri));
            } catch (android.content.ActivityNotFoundException e) {
                android.widget.Toast.makeText(this, "Não foi possível abrir o WhatsApp.", android.widget.Toast.LENGTH_LONG).show();
            }
        }
        return true;
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        Alerts.channels(this);
        if(Alerts.paired(this) && Alerts.allowed(this)) ChefApp.register(this);
        if (android.os.Build.VERSION.SDK_INT >= 31) {
            getSplashScreen().setOnExitAnimationListener(view -> view.remove());
        }
        root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.BLACK);
        root.setFitsSystemWindows(true);
        attempted=state!=null&&state.getBoolean("attempted");
        stage = new FrameLayout(this);
        stage.setBackgroundColor(Color.BLACK);
        stage.setFitsSystemWindows(true);
        root.setVisibility(android.view.View.INVISIBLE);
        stage.addView(root,new FrameLayout.LayoutParams(-1,-1));
        intro = new VideoView(this);
        FrameLayout.LayoutParams videoLayout=new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER);
        stage.addView(intro,videoLayout);
        setContentView(stage);
        intro.setOnPreparedListener(player -> { if (intro != null && !introFinished) { player.setVolume(0f,0f); launchHandler.removeCallbacks(introTimeout); launchHandler.postDelayed(introTimeout,Math.max(12000L,player.getDuration()+1500L)); intro.start(); } });
        intro.setOnCompletionListener(player -> finishIntro());
        intro.setOnErrorListener((player,what,extra) -> {finishIntro();return true;});
        intro.setVideoURI(Uri.parse("android.resource://"+getPackageName()+"/"+R.raw.founder_intro));
        launchHandler.postDelayed(introTimeout,8000);
        CrashNote.show(this);
    }
    private void createPanel(){
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setUserAgentString(settings.getUserAgentString() + " IVEPLAYFounderNative/1.4.2 IveAlerts/1 ChefBuild/1.4.6");
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setGeolocationEnabled(false);
        if (android.os.Build.VERSION.SDK_INT >= 26) settings.setSafeBrowsingEnabled(true);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web,false);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                return !req.isForMainFrame() || handleNavigation(req.getUrl());
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return handleNavigation(Uri.parse(url));
            }
            @Override public void onPageStarted(WebView view,String url,android.graphics.Bitmap icon){if(view==web){detach();pageReady=false;launchHandler.removeCallbacks(stable);}}
            @Override public void onPageFinished(WebView view, String url) {
                if(view!=web||url==null||!allowed(Uri.parse(url)))return;
                if("/admin".equals(Uri.parse(url).getPath())&&url.equals(view.getUrl())){
                    try{attach();}catch(IllegalStateException gone){detach();showError();return;}
                }
                view.evaluateJavascript("(function(){document.querySelectorAll('.panel-intro').forEach(e=>{e.querySelectorAll('video').forEach(v=>v.pause());e.remove()});var m=document.querySelector('main');if(m)m.inert=false;})()", value -> {
                    if(view!=web)return;
                    pageReady = true;
                    markStableLater();
                    revealPanel();
                });
            }
            @Override public boolean onRenderProcessGone(WebView view,android.webkit.RenderProcessGoneDetail detail){
                if(view==web)reason=exitCode(detail.didCrash());
                return rendererLost(view);
            }
            @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError failure) {
                handler.cancel();
                if(view==web)showError();
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError failure) {
                if(view==web&&req.isForMainFrame()) showError();
            }
        });
        root.addView(web,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,0,1));
    }
    private boolean attempted;
    private Button recovery;
    private final Runnable stable=()->{
        if(foreground&&pageReady&&web!=null&&error==null)attempted=false;
    };
    private final Runnable automatic=()->recover(false);
    private void scheduleRecovery(){
        launchHandler.removeCallbacks(automatic);
        if(foreground&&recovery!=null&&!attempted)launchHandler.postDelayed(automatic,1500);
    }
    private void markStableLater(){
        launchHandler.removeCallbacks(stable);
        if(attempted&&foreground&&pageReady&&error==null)launchHandler.postDelayed(stable,60000);
    }
    private void recover(boolean manual){
        if(!foreground||isFinishing()||isDestroyed()||web!=null||recovery==null||(!manual&&attempted))return;
        launchHandler.removeCallbacks(automatic);
        attempted=true;
        root.removeView(recovery);
        recovery=null;
        root.setGravity(Gravity.TOP);
        openPanel();
    }
    private void offerRecovery(){
        root.setVisibility(android.view.View.VISIBLE);
        root.setGravity(Gravity.CENTER);
        recovery=new Button(this);
        if(!reason.isEmpty())getSharedPreferences("chef_diag",MODE_PRIVATE).edit()
            .putString("last_renderer",reason).apply();
        if(attempted){
            clearLoading();
            recovery.setText("Reabrir painel");
        }else{
            recovery.setVisibility(android.view.View.GONE);
            showLogo();
        }
        recovery.setOnClickListener(v->{if(v==recovery)recover(true);});
        root.addView(recovery);
        scheduleRecovery();
    }
    @Override protected void onSaveInstanceState(Bundle state){
        state.putBoolean("attempted",attempted);
        super.onSaveInstanceState(state);
    }
    boolean rendererLost(WebView lost){
        if(lost!=web||lost==null)return true;
        web=null;
        detach();
        launchHandler.removeCallbacksAndMessages(null);
        clearLoading();
        root.removeView(lost);
        lost.destroy();
        if(isFinishing()||isDestroyed())return true;
        if(intro!=null){
            intro.setOnCompletionListener(null);intro.setOnErrorListener(null);
            intro.setOnPreparedListener(null);intro.stopPlayback();stage.removeView(intro);intro=null;
        }
        root.removeAllViews();
        introFinished=true;
        error=null;
        pageReady=false;
        root.setVisibility(android.view.View.VISIBLE);
        offerRecovery();
        return true;
    }
    private void showError() {
        if(web==null)return;
        if(error != null) return;
        web.setVisibility(android.view.View.GONE);
        error=new LinearLayout(this);
        error.setOrientation(LinearLayout.VERTICAL);
        error.setGravity(Gravity.CENTER);
        TextView message=new TextView(this);
        message.setText("Não foi possível conectar ao CHEF FUNDADOR. Confira sua conexão.");
        message.setTextColor(Color.WHITE);
        message.setGravity(Gravity.CENTER);
        Button retry=new Button(this);
        retry.setText("Tentar novamente");
        retry.setOnClickListener(v->{root.removeView(error);error=null;web.setVisibility(android.view.View.VISIBLE);loadPanel();});
        error.addView(message);
        error.addView(retry);
        root.addView(error,new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,0,1));
        revealPanel();
    }
    @Override protected void onPause(){foreground=false;launchHandler.removeCallbacks(automatic);launchHandler.removeCallbacks(stable);super.onPause();if(web!=null)CookieManager.getInstance().flush();}
    @Override protected void onDestroy(){detach();launchHandler.removeCallbacksAndMessages(null);if(intro!=null){intro.setOnCompletionListener(null);intro.setOnErrorListener(null);intro.setOnPreparedListener(null);intro.stopPlayback();intro=null;}if(web!=null){root.removeView(web);web.destroy();web=null;}super.onDestroy();}
}
