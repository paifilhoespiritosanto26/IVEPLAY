package com.iveplay.fundador;

import android.app.job.JobService;
import android.app.job.JobParameters;

public final class AlertJob extends JobService {
    @Override public boolean onStartJob(JobParameters params){
        if(!Alerts.paired(this)||WatchService.running)return false;
        Alerts.check(this,null,ok->jobFinished(params,false));
        return true;
    }
    @Override public boolean onStopJob(JobParameters params){return false;}
}
