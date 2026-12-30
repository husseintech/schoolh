package ps.almansour.school;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;

import androidx.activity.result.ActivityResult;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;

import org.json.JSONException;
import org.json.JSONObject;

/** يفتح نافذة الإيسكول ويعيد ما قُرئ إلى صفحة المزامنة، وهي للمدير فقط في المنصة. */
@CapacitorPlugin(name = "EschoolReader")
public class EschoolReaderPlugin extends Plugin {
    static boolean onSyncPage(String url) {
        Uri uri = Uri.parse("" + url);
        return "https".equals(uri.getScheme()) && MainActivity.SCHOOL_HOST.equals(uri.getHost())
            && ("" + uri.getPath()).startsWith("/absence/eschool-sync/");
    }

    @PluginMethod
    public void read(PluginCall call) {
        getActivity().runOnUiThread(() -> {
            if (!onSyncPage(getBridge().getWebView().getUrl())) {
                call.reject("القراءة متاحة من صفحة مزامنة الإيسكول فقط");
                return;
            }
            String request;
            try {
                JSONObject asked = new JSONObject(call.getString("request", "{}"));
                JSONObject clean = new JSONObject();
                clean.put("type", "start");
                clean.put("mode", asked.optString("mode"));
                clean.put("day", asked.optString("day"));
                JSONObject options = asked.optJSONObject("options");
                clean.put("options", options == null ? new JSONObject() : options);
                request = clean.toString();
            } catch (JSONException e) {
                call.reject("طلب القراءة غير مفهوم");
                return;
            }
            EschoolReaderActivity.result = null;
            Intent intent = new Intent(getContext(), EschoolReaderActivity.class);
            intent.putExtra(EschoolReaderActivity.REQUEST, request);
            startActivityForResult(call, intent, "finished");
        });
    }

    @ActivityCallback
    private void finished(PluginCall call, ActivityResult activityResult) {
        String payload = EschoolReaderActivity.result;
        EschoolReaderActivity.result = null;
        if (call == null) return;
        if (activityResult.getResultCode() != Activity.RESULT_OK || payload == null) {
            call.reject("أُغلقت نافذة الإيسكول قبل اكتمال القراءة، ولم يتغير شيء.");
            return;
        }
        JSObject data = new JSObject();
        data.put("payload", payload);
        call.resolve(data);
    }
}
