// "Ask Faizy" on the public website. Nothing is loaded and nothing is spent until
// the visitor presses the button: only then does the page ask the server for one
// conversation and load the voice provider's widget.
// Plain script, no framework: it must work before any bundle finishes loading.
(function () {
    "use strict";
    var WIDGET_SRC = "https://unpkg.com/@elevenlabs/convai-widget-embed";
    var busy = false;

    function say(box, key) {
        var note = box.querySelector(".fz-ask-note");
        note.textContent = box.getAttribute("data-" + key) || "";
        note.hidden = false;
        box.classList.add("has-note");
    }

    function start(box, button) {
        if (busy) { return; }
        busy = true;
        button.disabled = true;
        button.classList.add("is-loading");
        fetch("/faizy/assistant/start", {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: "{}",
            credentials: "same-origin",
        }).then(function (response) {
            return response.json().then(function (data) { return { status: response.status, data: data }; });
        }).then(function (result) {
            if (!result.data || !result.data.ok) {
                say(box, result.status === 429 ? "limit" : "unavailable");
                return;
            }
            var widget = document.createElement("elevenlabs-convai");
            widget.setAttribute("signed-url", result.data.signed_url);
            widget.setAttribute("dynamic-variables", JSON.stringify(result.data.variables || {}));
            widget.setAttribute("variant", "expanded");
            document.body.appendChild(widget);
            var script = document.createElement("script");
            script.src = WIDGET_SRC;
            script.async = true;
            script.onerror = function () { widget.remove(); box.hidden = false; say(box, "unavailable"); };
            document.body.appendChild(script);
            box.hidden = true;
        }).catch(function () {
            say(box, "unavailable");
        }).then(function () {
            busy = false;
            button.disabled = false;
            button.classList.remove("is-loading");
        });
    }

    document.addEventListener("click", function (ev) {
        var button = ev.target.closest(".fz-ask-button");
        if (!button) { return; }
        ev.preventDefault();
        start(button.closest(".fz-ask"), button);
    });
})();
