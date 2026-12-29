package com.iveplay.fundador;

import android.Manifest;
import android.app.*;
import android.app.job.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.os.Build;
import android.service.notification.StatusBarNotification;
import org.json.*;
import javax.net.ssl.HttpsURLConnection;
import java.io.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;

final class Alerts {
    static final String HOST="iveplay-painel-homologacao.onrender.com";
    static final String EVENTS="https://"+HOST+"/api/founder/android/events";
    static final String CHANNEL="chef.alerts", WATCH="chef.monitor";
    static final int JOB=14071, ONGOING=14072;
    private static final ExecutorService NETWORK=Executors.newSingleThreadExecutor();
    private static final Map<String,String> TITLES=new HashMap<>();
    static {
        TITLES.put("license_pix","Pix recebido • Licença ativada");
        TITLES.put("license_paid","Pagamento confirmado • Licença ativada");
        TITLES.put("activations","Ativação de MAC");
        TITLES.put("pix","Pix recebido");
        TITLES.put("sales","Nova venda");
        TITLES.put("player_registered","Teste do aplicativo iniciado");
        TITLES.put("customers","Novo cliente");
        TITLES.put("stream_request","Novo pedido de streaming");
        TITLES.put("stream_trial_ready","Teste de canais liberado");
        TITLES.put("stream_month_ready","Assinatura de canais liberada");
        TITLES.put("stream_review","Lista em revisão");
        TITLES.put("messages","Nova mensagem");
        TITLES.put("renewals","Aviso de renovação");
        TITLES.put("expiry_manual","Aviso de vencimento");
        TITLES.put("subscription_renewed","Mensalidade renovada");
        TITLES.put("withdrawals","Atualização de saque");
        TITLES.put("credits","Créditos recebidos");
        TITLES.put("expiry_7","Vencimento em 7 dias");
        TITLES.put("expiry_3","Vencimento em 3 dias");
        TITLES.put("expiry_1","Vencimento amanhã");
        TITLES.put("expiry_0","Vencimento hoje");
        TITLES.put("test","Chef Fundador • Aviso de conferência");
    }

    static SharedPreferences prefs(Context c){return c.getSharedPreferences("alerts",Context.MODE_PRIVATE);}
    static NotificationManager manager(Context c){return c.getSystemService(NotificationManager.class);}
    static void channels(Context c){
        if(Build.VERSION.SDK_INT>=26){
            NotificationChannel events=new NotificationChannel(CHANNEL,"Pagamentos, ativações e alertas",NotificationManager.IMPORTANCE_HIGH);
            events.enableVibration(true);
            events.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE);
            manager(c).createNotificationChannel(events);
            manager(c).createNotificationChannel(new NotificationChannel(WATCH,"Monitor contínuo",NotificationManager.IMPORTANCE_LOW));
        }
    }
    static boolean allowed(Context c){
        if(Build.VERSION.SDK_INT>=33 && c.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED)return false;
        if(Build.VERSION.SDK_INT>=24&&!manager(c).areNotificationsEnabled())return false;
        if(Build.VERSION.SDK_INT>=26){
            NotificationChannel ch=manager(c).getNotificationChannel(CHANNEL);
            if(ch==null||ch.getImportance()==NotificationManager.IMPORTANCE_NONE)return false;
        }
        return true;
    }
    static String hex(byte[] bytes){
        StringBuilder out=new StringBuilder(bytes.length*2);
        for(byte b:bytes)out.append(Integer.toHexString((b & 0xff)|0x100).substring(1));
        return out.toString();
    }
    static synchronized String device(Context c){
        SharedPreferences p=prefs(c);
        String key=p.getString("secret",null);
        if(key==null){
            byte[] b=new byte[32];new SecureRandom().nextBytes(b);key=hex(b);
            if(!p.edit().putString("secret",key).commit())throw new IllegalStateException("storage");
        }
        try{return hex(MessageDigest.getInstance("SHA-256").digest(key.getBytes(StandardCharsets.US_ASCII)));}
        catch(NoSuchAlgorithmException e){throw new IllegalStateException(e);}
    }
    static boolean paired(Context c){return prefs(c).getBoolean("paired",false);}
    static void schedule(Context c){
        prefs(c).edit().putBoolean("paired",true).apply();
        ChefApp.register(c);
        JobScheduler js=c.getSystemService(JobScheduler.class);
        for(JobInfo j:js.getAllPendingJobs())if(j.getId()==JOB)return;
        js.schedule(new JobInfo.Builder(JOB,new ComponentName(c,AlertJob.class))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).setPeriodic(900000L).setPersisted(true).build());
    }
    static void stop(Context c){
        prefs(c).edit().putBoolean("paired",false).apply();
        c.getSystemService(JobScheduler.class).cancel(JOB);
        c.stopService(new Intent(c,WatchService.class));
        manager(c).cancel(ONGOING);
    }
    static Notification.Builder base(Context c,String channel,String title,String message){
        Intent launch=new Intent(c,MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP|Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent open=PendingIntent.getActivity(c,0,launch,PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder builder=Build.VERSION.SDK_INT>=26?new Notification.Builder(c,channel):new Notification.Builder(c);
        return builder.setSmallIcon(R.drawable.ic_stat).setColor(0xffe4ac44).setContentTitle(title)
            .setContentText(message).setStyle(new Notification.BigTextStyle().bigText(message))
            .setContentIntent(open).setVisibility(Notification.VISIBILITY_PRIVATE).setShowWhen(true);
    }
    private static boolean shown(Context c,String id){
        for(StatusBarNotification n:manager(c).getActiveNotifications())
            if(id.equals(n.getTag()))return true;
        return false;
    }
    static void post(Context c,String id,String title,String detail){
        if(!allowed(c))return;
        Notification.Builder b=base(c,CHANNEL,title,detail).setAutoCancel(true).setOnlyAlertOnce(true);
        if(Build.VERSION.SDK_INT<26)b.setPriority(Notification.PRIORITY_HIGH).setDefaults(Notification.DEFAULT_ALL);
        manager(c).notify(id,14,b.build());
    }
    interface Result {void complete(boolean success);}
    static void check(Context ctx,String expected,Result done){
        Context c=ctx.getApplicationContext();
        NETWORK.execute(()->{
            boolean ok=false;
            try{
                channels(c);
                if(paired(c)&&allowed(c))ok=read(c,expected);
            }catch(Exception ignored){}
            if(done!=null)done.complete(ok);
        });
    }
    private static boolean read(Context c,String expected) throws Exception {
        SharedPreferences p=prefs(c);
        String key=p.getString("secret",null);
        if(key==null)return false;
        HttpsURLConnection con=(HttpsURLConnection)new URL(EVENTS).openConnection();
        con.setInstanceFollowRedirects(false);con.setUseCaches(false);
        con.setConnectTimeout(10000);con.setReadTimeout(12000);
        con.setRequestProperty("Authorization","Device "+key);
        con.setRequestProperty("Accept","application/json");
        con.setRequestProperty("User-Agent","IVEPLAYFounderNative/1.4.6");
        con.setRequestProperty("X-Ive-Alert-Details","1");
        try{
            int code=con.getResponseCode();
            if(!paired(c))return false;
            if(code==403&&con.getContentType()!=null&&con.getContentType().startsWith("application/json")){
                post(c,"renew","Autorização encerrada","Entre no Chef Fundador e autorize os avisos novamente.");
                stop(c);return false;
            }
            if(code!=200){
                if(code>=500)health(c,"incident","portal");
                return false;
            }
            ByteArrayOutputStream bytes=new ByteArrayOutputStream();
            try(InputStream in=con.getInputStream()){
                byte[] block=new byte[2048];int n;
                while((n=in.read(block))!=-1){
                    if(bytes.size()+n>65536)throw new IOException("size");
                    bytes.write(block,0,n);
                }
            }
            JSONObject result=new JSONObject(bytes.toString("UTF-8"));
            if(!paired(c))return false;
            accept(c,result);
            if(expected==null)return true;
            for(int i=0;i<25;i++){if(shown(c,expected))return true;Thread.sleep(200);}
            return false;
        }finally{con.disconnect();}
    }
    static String description(String kind,String detail){
        if(detail!=null && detail.length()<=190 &&
                detail.matches("(Original|Pro|Premium|Ultra HD) · MAC final [0-9A-F]{2}:[0-9A-F]{2}( · [0-9]{2}:[0-9]{2})?\\n[A-Za-zÀ-ÿ0-9$ .,/:]+"))
            return detail;
        switch(kind){
            case "test": return "Avisos ativos no Chef Fundador 1.4.6.";
            case "player_registered": return "Um aparelho iniciou o teste de 3 dias do aplicativo.";
            case "stream_month_ready": return "A lista mensal de canais está disponível no app.";
            case "stream_trial_ready": return "A lista de teste está disponível no app.";
            case "stream_review": return "Confira Streaming → Pendentes. Não gere outra lista.";
            case "stream_request": return "Novo pedido em Streaming → Pendentes.";
            case "license_pix": case "license_paid": return "O pagamento da licença foi confirmado e o app foi ativado.";
            case "activations": return "Licença ativada. Confira em Clientes e MACs.";
            case "messages": return "Você recebeu uma mensagem no painel.";
            case "pix": case "sales": return "Confira o lançamento no Financeiro.";
            default: return "Consulte as notificações do Chef Fundador.";
        }
    }
    static void accept(Context c,JSONObject result)throws JSONException{
        SharedPreferences p=prefs(c);
        JSONArray events=result.getJSONArray("events");
        Set<String> prior=p.getStringSet("shown",Collections.emptySet());
        // Preserve 1.4.1 history even when the server temporarily filters events.
        Set<String> older=p.getStringSet("shown_previous",Collections.emptySet());
        Set<String> seen=new HashSet<>(prior);
        for(int i=0;i<events.length();i++){
            JSONObject event=events.getJSONObject(i);
            String id=event.getString("id"),kind=event.getString("kind"),title=TITLES.get(kind);
            if(title==null||!id.matches("[a-f0-9]{32}")||older.contains(id)||seen.contains(id))continue;
            if(!allowed(c))return;
            post(c,id,title,description(kind,event.optString("detail","")));
            seen.add(id);
        }
        // Two bounded generations. Each server response contains at most 96 events.
        if(seen.size()>=192){
            p.edit().putStringSet("shown_previous",seen).remove("shown").apply();
        }else if(!seen.equals(prior)){
            p.edit().putStringSet("shown",seen).apply();
        }
        JSONObject health=result.optJSONObject("health");
        if(health!=null)health(c,health.optString("state"),health.optString("service"));
        long until=result.optLong("expires_at",0);
        if(until>0&&until-System.currentTimeMillis()/1000<604800&&p.getLong("warned",0)!=until){
            post(c,"expires","Renove os avisos do Android","Abra o Chef Fundador e entre na sua conta antes de vencer.");
            p.edit().putLong("warned",until).apply();
        }
    }
    static void health(Context c,String state,String service){
        SharedPreferences p=prefs(c);
        boolean old=p.getBoolean("incident",false);
        int count="incident".equals(state)?p.getInt("failures",0)+1:0;
        boolean issue=count>=2||("incident".equals(state)&&!"portal".equals(service));
        if(issue&&!old){
            post(c,"outage","Instabilidade no IVEPLAY","licenses".equals(service)?"Consultas de licença com falha. Abra a Central de Socorro.":"Falha no serviço. Confira a Central de Socorro.");
            p.edit().putBoolean("incident",true).apply();
        }else if(old&&"ok".equals(state)){
            post(c,"recovered","IVEPLAY voltou a responder","A Central de Socorro indica recuperação.");
            p.edit().putBoolean("incident",false).apply();
        }
        p.edit().putInt("failures",count).apply();
    }
}
