// launch_checkout.js —— 注入 Google One，查询指定 SKU 并拉起 Play 收银台
//
// 用法：由 launch_checkout.py / rotate_free_trials.py 加载。
// 选档策略：
//   1) 若指定 TARGET_OFFER_ID，则精确匹配该 offerId（找不到则报 no_offer，不误拉原价）
//   2) 未指定 TARGET_OFFER_ID 且 PREFER_FREE=true 时，优先挑 micros=="0" 且免费天数最长的 offer
//   3) 若该 SKU 无显式免费阶段（如专用隐式 EFT 变体），才回退取首个 offer 并标记 fallback=true
// 【不会自动点「订阅」】，弹出的收银台由人工确认。
var TARGET_PRODUCT = "g1.20tb";   // ← 可由 Python --sku 覆盖
var TARGET_OFFER_ID = null;       // ← 可由 Python --offer-id 精确指定
var PREFER_FREE = true;           // ← 未指定 offerId 时优先选免费 offer
var MODULE_APK = "/data/local/tmp/module_521.apk";

Java.perform(function () {
    var SUFFIX = String(Date.now()) + "_" + Math.floor(Math.random() * 1000000);
    var context = Java.use("android.app.ActivityThread").currentApplication().getApplicationContext();
    var Activity = Java.use("android.app.Activity");
    var ArrayList = Java.use("java.util.ArrayList");
    var List = Java.use("java.util.List");
    var Handler = Java.use("android.os.Handler");
    var Looper = Java.use("android.os.Looper");

    // --- 从模块 APK 里加载 BillingClient（Google One 自身不带计费库）---
    var DexClassLoader = Java.use("dalvik.system.DexClassLoader");
    var dexLoader = DexClassLoader.$new(
        MODULE_APK,
        context.getCodeCacheDir().getAbsolutePath(),
        null,
        context.getClassLoader()
    );
    Java.classFactory.loader = dexLoader;

    var BillingClient = Java.use("com.android.billingclient.api.BillingClient");
    var QueryProductDetailsParams = Java.use("com.android.billingclient.api.QueryProductDetailsParams");
    var QpdProduct = Java.use("com.android.billingclient.api.QueryProductDetailsParams$Product");
    var BillingFlowParams = Java.use("com.android.billingclient.api.BillingFlowParams");
    var BfpProductDetailsParams = Java.use("com.android.billingclient.api.BillingFlowParams$ProductDetailsParams");
    var PurchasesUpdatedListener = Java.use("com.android.billingclient.api.PurchasesUpdatedListener");
    var BillingClientStateListener = Java.use("com.android.billingclient.api.BillingClientStateListener");
    var ProductDetailsResponseListener = Java.use("com.android.billingclient.api.ProductDetailsResponseListener");
    var ProductDetails = Java.use("com.android.billingclient.api.ProductDetails");
    var SubscriptionOfferDetails = Java.use("com.android.billingclient.api.ProductDetails$SubscriptionOfferDetails");
    var PricingPhase = Java.use("com.android.billingclient.api.ProductDetails$PricingPhase");

    function S(o) { try { send(o); } catch (e) {} }

    function periodDays(p) {
        var m = /^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)W)?(?:(\d+)D)?$/.exec(String(p || ""));
        if (!m) return 0;
        var y = m[1] ? parseInt(m[1], 10) : 0;
        var mo = m[2] ? parseInt(m[2], 10) : 0;
        var w = m[3] ? parseInt(m[3], 10) : 0;
        var d = m[4] ? parseInt(m[4], 10) : 0;
        return y * 365 + mo * 30 + w * 7 + d;
    }

    // --- 购买结果回调（用户在收银台点确认/取消后触发）---
    var purchaseListener = Java.registerClass({
        name: "com.frida.paid.PL_" + SUFFIX,
        implements: [PurchasesUpdatedListener],
        methods: {
            onPurchasesUpdated: function (br, purchases) {
                S({ ev: "purchase_cb", code: br.getResponseCode(), msg: String(br.getDebugMessage() || "") });
            }
        }
    }).$new();

    // enablePendingPurchases 必须调，否则 build() 可能直接抛异常
    var bc = BillingClient.newBuilder(context).setListener(purchaseListener).enablePendingPurchases().build();

    // --- 连接结算服务：连上后把查询任务 post 到主线程 ---
    var stateListener = Java.registerClass({
        name: "com.frida.paid.SL_" + SUFFIX,
        implements: [BillingClientStateListener],
        methods: {
            onBillingSetupFinished: function (result) {
                S({ ev: "setup", code: result.getResponseCode() });
                if (result.getResponseCode() !== 0) return;
                Java.classFactory.loader = null;
                var mainHandler = Handler.$new(Looper.getMainLooper());
                Java.classFactory.loader = dexLoader;
                var Runnable = Java.use("java.lang.Runnable");
                mainHandler.post(Java.registerClass({
                    name: "com.frida.paid.QR_" + SUFFIX,
                    implements: [Runnable],
                    methods: { run: function () { doQuery(); } }
                }).$new());
            },
            onBillingServiceDisconnected: function () { S({ ev: "disc" }); }
        }
    }).$new();

    function doQuery() {
        var prodList = ArrayList.$new();
        prodList.add(QpdProduct.newBuilder().setProductId(TARGET_PRODUCT).setProductType("subs").build());
        var params = QueryProductDetailsParams.newBuilder().setProductList(prodList).build();
        bc.queryProductDetailsAsync(params, Java.registerClass({
            name: "com.frida.paid.PDL_" + SUFFIX,
            implements: [ProductDetailsResponseListener],
            methods: { onProductDetailsResponse: function (br, pdList) { onProducts(br, pdList); } }
        }).$new());
    }

    // --- 通过 ActivityThread.mActivities 反射拿前台 Activity（比 Java.choose 稳）---
    function getActivity() {
        try {
            Java.classFactory.loader = null;
            var AT = Java.use("android.app.ActivityThread");
            var acts = AT.currentActivityThread().mActivities.value;
            var it = acts.values().iterator();
            while (it.hasNext()) {
                var rec = it.next();
                var f = rec.getClass().getDeclaredField("activity");
                f.setAccessible(true);
                var a = Java.cast(f.get(rec), Activity);
                if (!a.isFinishing() && !a.isDestroyed()) { Java.classFactory.loader = dexLoader; return a; }
            }
            Java.classFactory.loader = dexLoader;
        } catch (e) {
            Java.classFactory.loader = dexLoader;
            S({ ev: "act_err", m: String(e) });
        }
        return null;
    }

    function onProducts(br, pdList) {
        var list = Java.cast(pdList, List);
        S({ ev: "products", n: list.size() });

        var exactHit = null;
        var bestFree = null;
        var bestFreeDays = -1;
        var firstFallback = null;

        for (var i = 0; i < list.size(); i++) {
            var pd = Java.cast(list.get(i), ProductDetails);
            var pid = String(pd.getProductId());
            var title = "";
            try { title = String(pd.getTitle()); } catch (e) {}
            var offers = pd.getSubscriptionOfferDetails();
            if (offers == null) continue;
            var ol = Java.cast(offers, List);
            for (var j = 0; j < ol.size(); j++) {
                var o = Java.cast(ol.get(j), SubscriptionOfferDetails);
                var phList = Java.cast(o.getPricingPhases().getPricingPhaseList(), List);
                var phases = [];
                for (var k = 0; k < phList.size(); k++) {
                    var p = Java.cast(phList.get(k), PricingPhase);
                    var pMicros = String(p.getPriceAmountMicros());
                    var pCur = "";
                    try { pCur = String(p.getPriceCurrencyCode()); } catch (e) {}
                    phases.push({
                        micros: pMicros,
                        cur: pCur,
                        period: String(p.getBillingPeriod()),
                        cycles: p.getBillingCycleCount(),
                        free: (pMicros === "0"),
                        fmt: String(p.getFormattedPrice())
                    });
                }
                var first = phases.length > 0 ? phases[0] : { micros: "-1", period: "", free: false };
                var rawOfferId = o.getOfferId();
                var offerId = rawOfferId == null ? "null" : String(rawOfferId);
                S({
                    ev: "offer",
                    product: pid,
                    title: title,
                    id: offerId,
                    micros: first.micros,
                    period: first.period,
                    free: first.free,
                    phases: phases
                });

                if (pid !== TARGET_PRODUCT) continue;
                var cand = { pd: pd, offer: o, id: offerId, first: first, phases: phases };
                if (TARGET_OFFER_ID != null) {
                    if (offerId === TARGET_OFFER_ID && exactHit == null) {
                        exactHit = cand;
                    }
                } else {
                    if (firstFallback == null) firstFallback = cand;
                    if (PREFER_FREE && first.free) {
                        var days = periodDays(first.period);
                        if (bestFree == null || days > bestFreeDays) {
                            bestFree = cand;
                            bestFreeDays = days;
                        }
                    }
                }
            }
        }

        var chosen = null;
        var isFallback = false;
        if (TARGET_OFFER_ID != null) {
            chosen = exactHit;
        } else if (PREFER_FREE && bestFree != null) {
            chosen = bestFree;
        } else {
            chosen = firstFallback;
            isFallback = (chosen != null && !chosen.first.free);
        }

        if (!chosen) { S({ ev: "no_offer", target: TARGET_PRODUCT, offerId: TARGET_OFFER_ID }); return; }

        S({
            ev: "selected",
            product: TARGET_PRODUCT,
            id: chosen.id,
            micros: chosen.first.micros,
            period: chosen.first.period,
            free: chosen.first.free,
            fallback: isFallback
        });

        var finalPd = chosen.pd;
        var finalToken = chosen.offer.getOfferToken();

        // 延迟 1.5s 再在 UI 线程拉收银台，等 Activity 渲染稳定
        Java.classFactory.loader = null;
        var launchHandler = Handler.$new(Looper.getMainLooper());
        Java.classFactory.loader = dexLoader;
        launchHandler.postDelayed(Java.registerClass({
            name: "com.frida.paid.LR_" + SUFFIX,
            implements: [Java.use("java.lang.Runnable")],
            methods: {
                run: function () {
                    try {
                        var uiAct = getActivity();          // UI 线程上重取当前 Activity
                        if (!uiAct) { S({ ev: "no_activity_ui" }); return; }
                        var pdp = BfpProductDetailsParams.newBuilder()
                            .setProductDetails(finalPd).setOfferToken(finalToken).build();
                        var l = ArrayList.$new(); l.add(pdp);
                        var flowParams = BillingFlowParams.newBuilder().setProductDetailsParamsList(l).build();
                        var r = bc.launchBillingFlow(Java.cast(uiAct, Activity), flowParams);
                        S({ ev: "launched", code: r.getResponseCode(), msg: String(r.getDebugMessage() || "") });
                    } catch (e) { S({ ev: "launch_err", m: String(e) }); }
                }
            }
        }).$new(), 1500);
    }

    bc.startConnection(stateListener);
});
setInterval(function () {}, 1000);   // 保持脚本存活
