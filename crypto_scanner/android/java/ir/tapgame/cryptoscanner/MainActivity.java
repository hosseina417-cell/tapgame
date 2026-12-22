package ir.tapgame.cryptoscanner;

import android.app.Activity;
import android.os.Bundle;
import android.view.WindowManager;
import android.webkit.ValueCallback;

/**
 * صفحه برنامه. موتور (WebView) در {@link Engine} نگه داشته می‌شود تا با روشن بودن
 * «پایش پس‌زمینه» پس از خروج از صفحه هم کار کند.
 */
public class MainActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Engine.attach(this);
        if (Engine.background(this)) {
            ScanService.start(this);
        }
    }

    void keepOn(boolean on) {
        if (on) {
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        } else {
            getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        }
    }

    @Override
    public void onBackPressed() {
        Engine.web(this).evaluateJavascript("window.onBack && window.onBack()",
                new ValueCallback<String>() {
                    @Override
                    public void onReceiveValue(String handled) {
                        if (!"true".equals(handled)) {
                            moveTaskToBack(true);
                        }
                    }
                });
    }

    @Override
    protected void onDestroy() {
        Engine.detach(this);
        super.onDestroy();
    }
}
