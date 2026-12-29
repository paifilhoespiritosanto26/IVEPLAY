package com.iveplay.fundador;

import android.content.Context;
import android.content.SharedPreferences;
import androidx.work.*;
import com.google.android.gms.tasks.Tasks;
import com.google.firebase.messaging.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;

/** Never display data from a push. Delegate to the same serialized reader as the monitor. */
public final class FounderMessaging extends FirebaseMessagingService {
    public interface Inbox {
        boolean refresh(Context context) throws InterruptedException;
    }
    private static SharedPreferences prefs(Context c) {
        return c.getSharedPreferences("alerts", Context.MODE_PRIVATE);
    }
    private static void enqueue(Context c, boolean register) {
        if (!prefs(c).getBoolean("paired",false)) return;
        OneTimeWorkRequest.Builder builder=new OneTimeWorkRequest.Builder(Sync.class)
            .setConstraints(new Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setInputData(new Data.Builder().putBoolean("register",register).build());
        if (!register && android.os.Build.VERSION.SDK_INT >= 31) builder.setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST);
        WorkManager.getInstance(c).enqueueUniqueWork(register?"chef-bind":"chef-fetch",
            ExistingWorkPolicy.APPEND_OR_REPLACE,builder.build());
    }
    public static void paired(Context context) { enqueue(context,true); }
    @Override public void onNewToken(String ignored) { paired(this); }
    @Override public void onDeletedMessages() { enqueue(this,false); }
    @Override public void onMessageReceived(RemoteMessage message) {
        if ("founder_sync_v1".equals(message.getData().get("kind"))) enqueue(this,false);
    }
    public static final class Sync extends Worker {
        public Sync(Context context, WorkerParameters params) { super(context,params); }
        private Result retryLater() { return getRunAttemptCount()<3 ? Result.retry() : Result.failure(); }
        @Override public Result doWork() {
            Context c=getApplicationContext();
            SharedPreferences p=prefs(c);
            String key=p.getString("secret","");
            if (!p.getBoolean("paired",false) || !key.matches("[0-9a-f]{64}")) return Result.success();
            try {
                if (!getInputData().getBoolean("register",false)) {
                    if (!(c instanceof Inbox)) return Result.failure();
                    return ((Inbox)c).refresh(c)?Result.success():retryLater();
                }
                String token=Tasks.await(FirebaseMessaging.getInstance().getToken(),15,TimeUnit.SECONDS);
                if (!p.getBoolean("paired",false) || !key.equals(p.getString("secret",""))) return Result.success();
                HttpsURLConnection con=(HttpsURLConnection)new URL(
                    "https://iveplay-painel-homologacao.onrender.com/api/founder/android").openConnection();
                try {
                    con.setInstanceFollowRedirects(false);
                    con.setConnectTimeout(7000);
                    con.setReadTimeout(10000);
                    con.setRequestMethod("POST");
                    con.setRequestProperty("Authorization","Device "+key);
                    con.setRequestProperty("Content-Type","application/json");
                    con.setDoOutput(true);
                    byte[] data=new JSONObject().put("fcm",token).toString().getBytes(StandardCharsets.UTF_8);
                    try(java.io.OutputStream out=con.getOutputStream()){ out.write(data); }
                    int status=con.getResponseCode();
                    if(status==200) return Result.success();
                    return status>=500 || status==429 ? retryLater():Result.failure();
                } finally { con.disconnect(); }
            } catch(InterruptedException ex) {
                Thread.currentThread().interrupt();
                return retryLater();
            } catch(Exception ex) { return retryLater(); }
        }
    }
}
