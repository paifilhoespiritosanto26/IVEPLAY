package com.iveplay.fundador;

import android.app.*;
import android.os.*;
import android.content.Intent;

public final class WatchService extends Service {
    static volatile boolean running;
    private final Handler timer=new Handler(Looper.getMainLooper());
    private final Runnable poll=new Runnable(){
        @Override public void run(){
            if(!Alerts.paired(WatchService.this)||!Alerts.allowed(WatchService.this)){stopSelf();return;}
            Alerts.check(WatchService.this,null,null);
            timer.postDelayed(this,120000);
        }
    };
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        if(intent==null||"pause".equals(intent.getAction())||!Alerts.paired(this)||!Alerts.allowed(this)){
            stopSelf();return START_NOT_STICKY;
        }
        Alerts.channels(this);
        PendingIntent pause=PendingIntent.getService(this,1,new Intent(this,WatchService.class).setAction("pause"),
                PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        Notification n=Alerts.base(this,Alerts.WATCH,"Chef Fundador • Monitor ativo","Consultas a cada 2 minutos enquanto o Android permitir.")
            .setOngoing(true).setShowWhen(false).setOnlyAlertOnce(true)
            .addAction(new Notification.Action.Builder(android.R.drawable.ic_media_pause,"Pausar monitor",pause).build()).build();
        try{startForeground(Alerts.ONGOING,n);}
        catch(IllegalStateException|SecurityException denied){
            running=false;stopSelf();return START_NOT_STICKY;
        }
        running=true;
        timer.removeCallbacks(poll);timer.post(poll);return START_NOT_STICKY;
    }
    @Override public void onDestroy(){running=false;timer.removeCallbacksAndMessages(null);stopForeground(true);super.onDestroy();}
    @Override public IBinder onBind(Intent intent){return null;}
}
