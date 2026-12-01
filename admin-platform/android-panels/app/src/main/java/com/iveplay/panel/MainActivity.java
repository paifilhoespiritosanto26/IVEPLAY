package com.iveplay.panel;

import android.app.Activity;
import android.os.Bundle;
import android.net.Uri;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.content.Intent;
import android.graphics.Color;
import android.widget.Toast;

public class MainActivity extends Activity {
    private WebView web;
    private Uri origin;
    private android.widget.VideoView intro;
    private final android.os.Handler timer=new android.os.Handler(android.os.Looper.getMainLooper());
    private boolean opened=false;
    private void openPortal(){
        if(opened || isFinishing() || isDestroyed()) return;
        opened=true;
        timer.removeCallbacksAndMessages(null);
        if(intro!=null){intro.stopPlayback();intro=null;}
        setContentView(web);
        web.loadUrl(BuildConfig.PORTAL+"/admin?panel="+BuildConfig.ROLE);
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        origin=Uri.parse(BuildConfig.PORTAL);
        web=new WebView(this);
        web.setBackgroundColor(Color.rgb(8,9,12));
        WebSettings settings=web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSupportMultipleWindows(false);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request){
                Uri uri=request.getUrl();
                if(!request.isForMainFrame()) return true;
                if("https".equals(uri.getScheme()) && origin.getHost().equalsIgnoreCase(uri.getHost()) && (uri.getPort()==-1 || uri.getPort()==443) && ("/admin".equals(uri.getPath()) || "/".equals(uri.getPath()))) return false;
                if("https".equals(uri.getScheme())){
                    try { startActivity(new Intent(Intent.ACTION_VIEW,uri)); }
                    catch(Exception e){ Toast.makeText(MainActivity.this,"Não foi possível abrir o link",Toast.LENGTH_SHORT).show(); }
                }
                return true;
            }
        });
        web.setDownloadListener((url,agent,disposition,mime,length)->{
            Uri uri=Uri.parse(url);
            if("https".equals(uri.getScheme())){
                try {startActivity(new Intent(Intent.ACTION_VIEW,uri));}catch(Exception e){Toast.makeText(this,"Download indisponível",Toast.LENGTH_SHORT).show();}
            }
        });
        int icon=getResources().getIdentifier("panel_icon","drawable",getPackageName());
        if(icon!=0 && getActionBar()!=null) getActionBar().setIcon(icon);
        int video=getResources().getIdentifier("panel_intro","raw",getPackageName());
        if(state!=null || video==0){openPortal();return;}
        intro=new android.widget.VideoView(this);
        android.widget.FrameLayout frame=new android.widget.FrameLayout(this);
        frame.setBackgroundColor(Color.BLACK);
        android.widget.FrameLayout.LayoutParams params=new android.widget.FrameLayout.LayoutParams(-1,-1,android.view.Gravity.CENTER);
        frame.addView(intro,params);
        setContentView(frame);
        intro.setOnCompletionListener(player->openPortal());
        intro.setOnErrorListener((player,what,extra)->{openPortal();return true;});
        intro.setOnClickListener(view->openPortal());
        intro.setVideoURI(Uri.parse("android.resource://"+getPackageName()+"/"+video));
        timer.postDelayed(()->openPortal(),14000);
        intro.start();
    }
    @Override protected void onPause(){if(intro!=null)intro.pause();super.onPause();}
    @Override protected void onResume(){super.onResume();if(intro!=null)intro.start();}
    @Override public void onBackPressed(){if(!opened){openPortal();return;}if(web!=null&&web.canGoBack())web.goBack();else super.onBackPressed();}
    @Override protected void onDestroy(){timer.removeCallbacksAndMessages(null);if(intro!=null){intro.stopPlayback();intro=null;}if(web!=null){web.stopLoading();web.destroy();}super.onDestroy();}
}
