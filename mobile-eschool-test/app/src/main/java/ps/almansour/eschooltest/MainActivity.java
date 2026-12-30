package ps.almansour.eschooltest;

import android.app.Activity;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONException;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;

/**
 * تجربة مستقلة: هل يقبل الإيسكول (وMicrosoft) الدخول من داخل تطبيق، وهل يعمل قارئ الإضافة فيه؟
 * قراءة فقط، ولا يتصل بالمنصة، ولا يحفظ كلمة المرور، ويمسح الجلسة عند إغلاقه.
 */
public class MainActivity extends Activity {
    private static final String START = "https://eschool.edu.ps/";
    private final Handler handler = new Handler(Looper.getMainLooper());
    private WebView web;
    private TextView status;
    private Button check;
    private boolean reading;
    private int waited;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setLayoutDirection(View.LAYOUT_DIRECTION_RTL);
        int pad = (int) (10 * getResources().getDisplayMetrics().density);

        status = new TextView(this);
        status.setPadding(pad, pad, pad, pad);
        status.setTextSize(15);
        status.setText("1) سجّل الدخول إلى الإيسكول بحساب المدرسة.\n2) بعد الدخول اضغط «افحص القراءة».");
        check = new Button(this);
        check.setText("افحص القراءة");
        check.setOnClickListener(v -> startRead());
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                boolean secure = "https".equals(request.getUrl().getScheme());
                if (!secure && request.isForMainFrame()) show("طلبت الصفحة فتح رابط خارج التطبيق: " + request.getUrl().getScheme());
                return !secure;
            }

            @Override
            public void onPageStarted(WebView view, String url, Bitmap icon) {
                if (reading) finishRead("انتقلت الصفحة أثناء القراءة. أعد المحاولة.");
                setTitle("" + Uri.parse(url).getHost());
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) show("تعذر فتح " + request.getUrl().getHost() + ": " + error.getDescription());
            }

            @Override
            public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                if (request.isForMainFrame()) show("ردّ " + request.getUrl().getHost() + " بخطأ " + response.getStatusCode());
            }
        });
        root.addView(status);
        root.addView(check);
        root.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(root);
        web.loadUrl(START);
    }

    private void show(String text) {
        status.setText(text);
    }

    private boolean onEschool() {
        Uri uri = Uri.parse("" + web.getUrl());
        String host = "" + uri.getHost();
        return "https".equals(uri.getScheme()) && (host.equals("eschool.edu.ps") || host.equals("www.eschool.edu.ps"));
    }

    private void startRead() {
        if (reading) return;
        if (!onEschool()) {
            show("أكمل تسجيل الدخول أولاً حتى تعود إلى صفحة الإيسكول. الصفحة الآن: " + Uri.parse("" + web.getUrl()).getHost());
            return;
        }
        String script;
        try {
            script = asset("reader.js") + "\n" + asset("check.js");
        } catch (IOException e) {
            show("ملف القراءة ناقص من التطبيق: " + e.getMessage());
            return;
        }
        reading = true;
        waited = 0;
        check.setEnabled(false);
        show("جارٍ القراءة من الإيسكول...");
        web.evaluateJavascript(script, null);
        handler.postDelayed(this::poll, 1000);
    }

    // لا نكشف للصفحات أي واجهة من التطبيق: نسأل الصفحة عن النتيجة كل ثانية
    private void poll() {
        if (!reading) return;
        if (++waited > 180) {
            finishRead("لم تكتمل القراءة خلال 3 دقائق.");
            return;
        }
        web.evaluateJavascript("window.__schoolCheck || ''", value -> {
            if (!reading) return;
            String text = "";
            try {
                text = new JSONArray("[" + value + "]").optString(0, "");
            } catch (JSONException e) { /* نعيد السؤال */ }
            if (text.isEmpty()) handler.postDelayed(this::poll, 1000);
            else finishRead(text);
        });
    }

    private void finishRead(String text) {
        reading = false;
        check.setEnabled(true);
        show(text);
    }

    private String asset(String name) throws IOException {
        try (InputStream in = getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
            return out.toString("UTF-8");
        }
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        if (isFinishing()) {
            CookieManager.getInstance().removeAllCookies(null);
            CookieManager.getInstance().flush();
            web.clearCache(true);
        }
        web.destroy();
        super.onDestroy();
    }
}
