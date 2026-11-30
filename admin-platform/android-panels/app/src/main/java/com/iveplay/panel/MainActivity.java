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
        setContentView(web);
        web.loadUrl(BuildConfig.PORTAL+"/admin?panel="+BuildConfig.ROLE);
    }
    @Override public void onBackPressed(){if(web!=null&&web.canGoBack())web.goBack();else super.onBackPressed();}
    @Override protected void onDestroy(){if(web!=null){web.stopLoading();web.destroy();}super.onDestroy();}
}
