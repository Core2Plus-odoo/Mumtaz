/* Phone alerts for the partner portal (decision 84).
   Plain script, no framework: it has to run on old Android phones. */
(function () {
    "use strict";
    // On the jobs screen: a nudge to the account screen, only for a phone that
    // can take alerts, has not refused them and has none yet.
    var nudge = document.getElementById("fz-push-nudge");
    if (nudge && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window &&
            Notification.permission !== "denied") {
        navigator.serviceWorker.register("/vendor/sw.js", { scope: "/vendor" }).then(function (registration) {
            return registration.pushManager.getSubscription();
        }).then(function (subscription) {
            if (!subscription) { nudge.style.display = ""; }
        }).catch(function () {});
    }
    var box = document.getElementById("fz-push");
    if (!box) { return; }
    var text = document.getElementById("fz-push-text");
    var button = document.getElementById("fz-push-button");
    var words = box.dataset;

    function show(message, label) {
        text.textContent = message;
        if (label) { button.textContent = label; button.style.display = ""; } else { button.style.display = "none"; }
        box.style.display = "";
    }
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window) || !words.key) {
        show(words.none, "");
        return;
    }
    function keyBytes(value) {
        var padded = (value + "===".slice((value.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
        var raw = window.atob(padded);
        var bytes = new Uint8Array(raw.length);
        for (var i = 0; i < raw.length; i++) { bytes[i] = raw.charCodeAt(i); }
        return bytes;
    }
    function post(url, values) {
        var body = new URLSearchParams(values);
        body.append("csrf_token", words.csrf);
        return fetch(url, { method: "POST", credentials: "same-origin", body: body }).then(function (reply) {
            if (!reply.ok) { throw new Error("refused"); }
            return reply.json();
        });
    }
    function tell(subscription) {
        var keys = subscription.toJSON().keys || {};
        return post("/vendor/push/on", { endpoint: subscription.endpoint, p256dh: keys.p256dh || "", auth: keys.auth || "" });
    }
    navigator.serviceWorker.register("/vendor/sw.js", { scope: "/vendor" }).then(function (registration) {
        function draw(subscription) {
            if (Notification.permission === "denied") { show(words.blocked, ""); return; }
            if (subscription) { show(words.on, words.turnOff); } else { show(words.hint, words.turnOn); }
        }
        registration.pushManager.getSubscription().then(function (subscription) {
            draw(subscription);
            // Keep the office's copy fresh: the phone may have changed hands or language.
            if (subscription) { tell(subscription).catch(function () {}); }
        });
        button.addEventListener("click", function () {
            button.disabled = true;
            registration.pushManager.getSubscription().then(function (subscription) {
                if (subscription) {
                    var endpoint = subscription.endpoint;
                    return subscription.unsubscribe().then(function () {
                        return post("/vendor/push/off", { endpoint: endpoint });
                    }).then(function () { draw(null); });
                }
                return Notification.requestPermission().then(function (answer) {
                    if (answer !== "granted") { draw(null); return null; }
                    return registration.pushManager.subscribe({
                        userVisibleOnly: true, applicationServerKey: keyBytes(words.key)
                    }).then(function (created) {
                        return tell(created).then(function () { draw(created); });
                    });
                });
            }).catch(function () {
                show(words.failed, words.turnOn);
            }).then(function () { button.disabled = false; });
        });
    }).catch(function () { show(words.none, ""); });
})();
