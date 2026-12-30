package ps.almansour.school;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;

/**
 * نافذة الإيسكول داخل التطبيق: المدير يسجّل الدخول في صفحة الإيسكول نفسها، ثم يعمل قارئ الإضافة
 * (background.js) كما هو. قراءة فقط، ولا يرى التطبيق كلمة المرور ولا يحفظها.
 */
public class EschoolReaderActivity extends AppCompatActivity {
    static final String REQUEST = "request";
    /** ما قُرئ. قد يتجاوز حد Intent (نحو 1 م.ب)، فيُسلَّم من الذاكرة ويُمسح فوراً. */
    static String result;

    private static final String HOME = "https://eschool.edu.ps/";
    private static final int GREEN = Color.rgb(10, 71, 51);
    private static final int MAX_SECONDS = 900;
    private static final String[] LOGIN_SITES = {
        "https://eschool.edu.ps/", "https://www.eschool.edu.ps/", "https://login.microsoftonline.com/",
        "https://login.microsoft.com/", "https://login.live.com/"};

    private final Handler handler = new Handler(Looper.getMainLooper());
    private WebView web;
    private TextView status;
    private Button read;
    private Button signOut;
    private View cover;
    private boolean reading;
    private int seconds;
    private int automatic;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(build());
        WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView()).setAppearanceLightStatusBars(false);
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                if (!reading && web.canGoBack()) web.goBack();
                else finish();
            }
        });
        show("سجّل الدخول إلى الإيسكول بحساب المدرسة، وستبدأ القراءة وحدها.");
        web.loadUrl(HOME);
    }

    private View build() {
        float density = getResources().getDisplayMetrics().density;
        int pad = (int) (10 * density);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        root.setBackgroundColor(GREEN);
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars()
                | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });

        status = new TextView(this);
        status.setTextColor(Color.WHITE);
        status.setTextSize(15);
        status.setPadding(pad, pad, pad, 0);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);

        LinearLayout buttons = new LinearLayout(this);
        read = button("ابدأ القراءة", v -> startReading());
        signOut = button("خروج من الإيسكول", v -> forgetLogin());
        buttons.addView(read, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        buttons.addView(signOut, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        buttons.addView(button("إغلاق", v -> finish()), new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));

        FrameLayout body = new FrameLayout(this);
        web = createWebView(this);
        body.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        // أثناء القراءة تُغطّى الصفحة حتى لا تنقطع بلمسة
        FrameLayout shade = new FrameLayout(this);
        shade.setBackgroundColor(Color.argb(200, 255, 255, 255));
        shade.setClickable(true);
        shade.addView(new ProgressBar(this), new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
            ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER));
        shade.setVisibility(View.GONE);
        cover = shade;
        body.addView(shade, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        root.addView(status);
        root.addView(buttons);
        root.addView(body, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        return root;
    }

    private Button button(String text, View.OnClickListener action) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setOnClickListener(action);
        return b;
    }

    private WebView createWebView(Context context) {
        WebView view = new WebView(context);
        view.getSettings().setJavaScriptEnabled(true);
        view.getSettings().setDomStorageEnabled(true);
        view.getSettings().setAllowFileAccess(false);
        view.getSettings().setAllowContentAccess(false);
        view.getSettings().setBuiltInZoomControls(true);
        view.getSettings().setDisplayZoomControls(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(view, true);
        view.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest request) {
                return !"https".equals(request.getUrl().getScheme());
            }

            @Override
            public void onPageStarted(WebView v, String url, Bitmap icon) {
                if (reading) stopReading("انتقلت صفحة الإيسكول أثناء القراءة. اضغط «ابدأ القراءة» مرة أخرى.");
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                if (reading || automatic >= 2 || !onEschool()) return;
                // رابط الخروج يظهر للمسجَّل فقط: تبدأ القراءة وحدها بعد الدخول
                v.evaluateJavascript("!!document.querySelector('a[href*=\"logout.php\"]')", found -> {
                    if ("true".equals(found) && !reading && automatic < 2) {
                        automatic++;
                        startReading();
                    }
                });
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) show("تعذر فتح " + request.getUrl().getHost() + ". تحقق من الإنترنت ثم أعد المحاولة.");
            }

            @Override
            public void onReceivedHttpError(WebView v, WebResourceRequest request, WebResourceResponse response) {
                if (request.isForMainFrame()) show("ردّ " + request.getUrl().getHost() + " بخطأ " + response.getStatusCode() + ".");
            }
        });
        return view;
    }

    private void show(String text) {
        status.setText(text);
    }

    private boolean onEschool() {
        Uri uri = Uri.parse("" + web.getUrl());
        return "https".equals(uri.getScheme())
            && ("eschool.edu.ps".equals(uri.getHost()) || "www.eschool.edu.ps".equals(uri.getHost()));
    }

    private void startReading() {
        if (reading) return;
        if (!onEschool()) {
            show("أكمل تسجيل الدخول أولاً حتى تعود إلى صفحة الإيسكول.");
            return;
        }
        String script;
        try {
            script = asset(this, "eschool/runner_head.js") + "\n" + asset(this, "background.js") + "\n"
                + asset(this, "eschool/runner_tail.js") + "\nwindow.__schoolReader.start(" + getIntent().getStringExtra(REQUEST) + ");";
        } catch (IOException e) {
            show("ملفات القراءة ناقصة من التطبيق. أعد تثبيته.");
            return;
        }
        reading = true;
        seconds = 0;
        busy(true);
        show("جارٍ القراءة من الإيسكول... لا تغلق التطبيق.");
        web.evaluateJavascript(script, null);
        handler.postDelayed(this::poll, 1000);
    }

    // لا تُكشف لصفحات الإنترنت أي واجهة من التطبيق: نسأل الصفحة عن التقدم كل ثانية
    private void poll() {
        if (!reading) return;
        if (++seconds > MAX_SECONDS) {
            stopReading("استغرقت القراءة وقتاً طويلاً فتوقفت. جرّب صفاً واحداً.");
            return;
        }
        web.evaluateJavascript("(function(){var r=window.__schoolReader;return r?JSON.stringify({text:r.text,error:r.error,done:!!r.payload}):''})()", value -> {
            if (!reading) return;
            JSONObject progress;
            try {
                progress = new JSONObject(unquote(value));
            } catch (JSONException e) {
                handler.postDelayed(this::poll, 1000);
                return;
            }
            if (!progress.optString("error").isEmpty()) stopReading(progress.optString("error"));
            else if (progress.optBoolean("done")) deliver();
            else {
                if (!progress.optString("text").isEmpty()) show(progress.optString("text"));
                handler.postDelayed(this::poll, 1000);
            }
        });
    }

    private void deliver() {
        web.evaluateJavascript("window.__schoolReader.payload", value -> {
            if (!reading) return;
            String payload = unquote(value);
            if (payload.isEmpty()) {
                stopReading("تعذر استلام نتيجة القراءة. أعد المحاولة.");
                return;
            }
            reading = false;
            result = payload;
            setResult(RESULT_OK);
            finish();
        });
    }

    private void stopReading(String text) {
        reading = false;
        handler.removeCallbacksAndMessages(null);
        busy(false);
        show(text);
    }

    private void busy(boolean on) {
        read.setEnabled(!on);
        signOut.setEnabled(!on);
        cover.setVisibility(on ? View.VISIBLE : View.GONE);
        if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    /** يمسح دخول الإيسكول وMicrosoft فقط، ويبقى الدخول إلى منصة المدرسة كما هو. */
    private void forgetLogin() {
        CookieManager cookies = CookieManager.getInstance();
        for (String site : LOGIN_SITES) {
            String all = cookies.getCookie(site);
            if (all == null) continue;
            String host = "" + Uri.parse(site).getHost();
            for (String cookie : all.split(";")) {
                String expired = cookie.split("=", 2)[0].trim() + "=; Max-Age=0; Path=/; Secure";
                cookies.setCookie(site, expired);
                for (String domain = host; domain.indexOf('.') > 0 && domain.indexOf('.') != domain.lastIndexOf('.')
                    || domain.equals("microsoftonline.com") || domain.equals("microsoft.com") || domain.equals("live.com");
                     domain = domain.substring(domain.indexOf('.') + 1)) {
                    cookies.setCookie(site, expired + "; Domain=" + domain);
                }
            }
        }
        cookies.flush();
        automatic = 0;
        show("سُجّل الخروج من الإيسكول في هذا التطبيق.");
        web.clearHistory();
        web.loadUrl(HOME);
    }

    private static String unquote(String value) {
        try {
            return new JSONArray("[" + value + "]").optString(0, "");
        } catch (JSONException e) {
            return "";
        }
    }

    static String asset(Context context, String name) throws IOException {
        try (InputStream in = context.getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
            return out.toString("UTF-8");
        }
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        web.destroy();
        super.onDestroy();
    }
}
