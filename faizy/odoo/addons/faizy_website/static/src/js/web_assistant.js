// "Ask Faizy" on the public website.
// Ready answers come first: they are fetched once from our own server and matched
// here in the browser, so they cost nothing. An AI conversation (typed, or by voice)
// starts only when the visitor presses one of the AI buttons.
// Plain script, no framework: it must work before any bundle finishes loading.
(function () {
    "use strict";
    var WIDGET_SRC = "https://unpkg.com/@elevenlabs/convai-widget-embed";
    var data = null, lang = "en", busy = false, widgetLoaded = false;
    var TEXT = {
        en: {
            mother: "My mother", father: "My father", family: "My whole family",
            feel: {
                mother: "A mother's care is the hardest thing to leave behind. Here is how Faizy can be there for her.",
                father: "It is hard to be far when your father needs something done. Here is how Faizy can be there for him.",
                family: "Looking after a whole household from far away is a lot to carry. Here is how Faizy can help.",
            },
            more: "Ask me anything else, or pick a question.", back: "Other questions",
            none: "I do not have a ready answer for that one. You can ask the Faizy AI assistant, or message the Faizy team on WhatsApp.",
            limit: "The Faizy AI assistant has reached today's limit. Please message the Faizy team on WhatsApp.",
            unavailable: "The Faizy AI assistant is not available right now. Please message the Faizy team on WhatsApp.",
            placeholder: "Type your question",
        },
        ur: {
            mother: "میری والدہ", father: "میرے والد", family: "میرا پورا گھر",
            feel: {
                mother: "ماں سے دور رہنا سب سے مشکل ہوتا ہے۔ دیکھیں فیضی ان کے لیے کیا کر سکتا ہے۔",
                father: "جب والد کو کوئی کام ہو اور آپ دور ہوں تو دل پریشان رہتا ہے۔ دیکھیں فیضی ان کے لیے کیا کر سکتا ہے۔",
                family: "دور بیٹھ کر پورے گھر کی فکر کرنا آسان نہیں۔ دیکھیں فیضی کیسے مدد کر سکتا ہے۔",
            },
            more: "کچھ اور پوچھیں، یا کوئی سوال چنیں۔", back: "دوسرے سوال",
            none: "اس کا تیار جواب میرے پاس نہیں۔ آپ فیضی اے آئی اسسٹنٹ سے پوچھ سکتے ہیں، یا واٹس ایپ پر فیضی ٹیم کو پیغام بھیجیں۔",
            limit: "فیضی اے آئی اسسٹنٹ آج کی حد تک پہنچ گیا ہے۔ براہ کرم واٹس ایپ پر فیضی ٹیم کو پیغام بھیجیں۔",
            unavailable: "فیضی اے آئی اسسٹنٹ اس وقت دستیاب نہیں۔ براہ کرم واٹس ایپ پر فیضی ٹیم کو پیغام بھیجیں۔",
            placeholder: "اپنا سوال لکھیں",
        },
    };

    function el(tag, cls, text) {
        var node = document.createElement(tag);
        if (cls) { node.className = cls; }
        if (text !== undefined) { node.textContent = text; }
        return node;
    }

    // One short line, then at most a short list: never a wall of text.
    function bubble(box, who, text, points, numbered, title) {
        var log = box.querySelector(".fz-ask-log");
        var node = el("div", "fz-ask-msg fz-ask-msg--" + who);
        if (title) { node.appendChild(el("strong", "fz-ask-title", title)); }
        if (text) { node.appendChild(el("span", "fz-ask-line", text)); }
        if (points && points.length) {
            var list = el(numbered ? "ol" : "ul", "fz-ask-list");
            points.forEach(function (point) { list.appendChild(el("li", null, point)); });
            node.appendChild(list);
        }
        if (/[؀-ۿ]/.test(text || (points || []).join(" "))) { node.setAttribute("dir", "rtl"); node.setAttribute("lang", "ur"); }
        log.appendChild(node);
        // A short answer is shown whole; a long one from its first line.
        log.scrollTop = node.offsetHeight < log.clientHeight
            ? log.scrollHeight : Math.max(0, node.offsetTop - log.offsetTop - 8);
    }

    function chips(box, items) {
        var row = box.querySelector(".fz-ask-chips");
        row.textContent = "";
        items.forEach(function (item) {
            var button = el("button", "fz-ask-chip", item.label);
            button.type = "button";
            button.addEventListener("click", item.run);
            row.appendChild(button);
        });
    }

    function reply(box, entry) {
        bubble(box, "bot", entry.a[lang], entry.points && entry.points[lang], entry.numbered);
        if (entry.groups) {
            groupChips(box, entry);
            // The chip rows just grew and pushed the invitation out of view.
            var log = box.querySelector(".fz-ask-log");
            log.scrollTop = log.scrollHeight;
        }
    }

    function answer(box, entry) {
        bubble(box, "user", entry.q[lang]);
        reply(box, entry);
    }

    // The areas Faizy works in, one tap each, instead of one long list.
    function groupChips(box, entry) {
        chips(box, entry.groups.map(function (group) {
            return { label: group.name, run: function () {
                bubble(box, "user", group.name);
                bubble(box, "bot", "", group.items, false, group.name);
            } };
        }).concat([{ label: TEXT[lang].back, run: function () { mainChips(box); } }]));
    }

    function mainChips(box) {
        chips(box, data.answers.filter(function (a) { return a.chip; }).map(function (a) {
            return { label: a.q[lang], run: function () { answer(box, a); } };
        }));
    }

    function find(text) {
        var clean = " " + text.toLowerCase().replace(/[?!.,؟،۔]/g, " ").replace(/\s+/g, " ") + " ";
        var best = null, bestScore = 0;
        data.answers.forEach(function (a) {
            var score = 0;
            a.keys.forEach(function (key) {
                var k = key.toLowerCase();
                // Latin words must match whole; Urdu words may carry endings.
                if (/[؀-ۿ]/.test(k) ? clean.indexOf(k) !== -1 : clean.indexOf(" " + k + " ") !== -1) {
                    score += k.length > 4 ? 2 : 1;
                }
            });
            // A named service beats a general answer on a tie.
            if (score > bestScore || (score === bestScore && score && a.id.indexOf("svc_") === 0)) {
                best = a; bestScore = score;
            }
        });
        return best;
    }

    function greet(box) {
        box.querySelector(".fz-ask-log").textContent = "";
        box.querySelector(".fz-ask-input").setAttribute("placeholder", TEXT[lang].placeholder);
        box.querySelector(".fz-ask-panel").setAttribute("dir", lang === "ur" ? "rtl" : "ltr");
        bubble(box, "bot", data.greeting[lang]);
        chips(box, ["mother", "father", "family"].map(function (who) {
            return { label: TEXT[lang][who], run: function () {
                bubble(box, "user", TEXT[lang][who]);
                bubble(box, "bot", TEXT[lang].feel[who]);
                var services = data.answers.filter(function (a) { return a.id === "services"; })[0];
                if (services) { reply(box, services); } else { mainChips(box); }
            } };
        }).concat([{ label: data.answers[0].q[lang], run: function () { answer(box, data.answers[0]); mainChips(box); } }]));
    }

    function open(box) {
        var panel = box.querySelector(".fz-ask-panel");
        panel.hidden = false;
        box.classList.add("is-open");
        if (data) { return; }
        fetch("/faizy/assistant/answers", { headers: { Accept: "application/json" }, credentials: "same-origin" })
            .then(function (response) { return response.json(); })
            .then(function (payload) {
                data = payload;
                box.querySelector(".fz-ask-whatsapp").setAttribute("href", data.whatsapp_url);
                ["text", "voice"].forEach(function (mode) {
                    var button = box.querySelector('[data-ai="' + mode + '"]');
                    if (button) { button.hidden = data.modes.indexOf(mode) === -1; }
                });
                greet(box);
            })
            .catch(function () { bubble(box, "bot", TEXT.en.unavailable); });
    }

    function startAi(box, mode, button) {
        if (busy) { return; }
        busy = true;
        button.disabled = true;
        fetch("/faizy/assistant/start", {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({ mode: mode }),
            credentials: "same-origin",
        }).then(function (response) {
            return response.json().then(function (body) { return { status: response.status, body: body }; });
        }).then(function (result) {
            if (!result.body || !result.body.ok) {
                bubble(box, "bot", TEXT[lang][result.status === 429 ? "limit" : "unavailable"]);
                return;
            }
            var old = document.querySelector("elevenlabs-convai");
            if (old) { old.remove(); }
            var widget = document.createElement("elevenlabs-convai");
            widget.setAttribute("signed-url", result.body.signed_url);
            widget.setAttribute("dynamic-variables", JSON.stringify(result.body.variables || {}));
            widget.setAttribute("variant", "expanded");
            // Typed chat opens in the panel's language. Voice always listens in
            // Urdu mode: in English mode the visitor's Urdu speech was written
            // out in Hindi script, and Urdu mode understands English too.
            widget.setAttribute("override-language", mode === "voice" || lang === "ur" ? "ur" : "en");
            document.body.appendChild(widget);
            if (!widgetLoaded) {
                var script = document.createElement("script");
                script.src = WIDGET_SRC;
                script.async = true;
                script.onerror = function () { widget.remove(); box.hidden = false; bubble(box, "bot", TEXT[lang].unavailable); };
                document.body.appendChild(script);
                widgetLoaded = true;
            }
            box.hidden = true;
        }).catch(function () {
            bubble(box, "bot", TEXT[lang].unavailable);
        }).then(function () {
            busy = false;
            button.disabled = false;
        });
    }

    document.addEventListener("click", function (ev) {
        var box = ev.target.closest(".fz-ask");
        if (!box) { return; }
        var ai = ev.target.closest("[data-ai]");
        if (ai) { ev.preventDefault(); startAi(box, ai.getAttribute("data-ai"), ai); return; }
        if (ev.target.closest(".fz-ask-close")) {
            box.querySelector(".fz-ask-panel").hidden = true;
            box.classList.remove("is-open");
            return;
        }
        var toggle = ev.target.closest(".fz-ask-lang");
        if (toggle && data) { lang = lang === "en" ? "ur" : "en"; toggle.textContent = lang === "en" ? "اردو" : "English"; greet(box); return; }
        if (ev.target.closest(".fz-ask-button")) { ev.preventDefault(); open(box); }
    });

    document.addEventListener("submit", function (ev) {
        var form = ev.target.closest(".fz-ask-form");
        if (!form) { return; }
        ev.preventDefault();
        var box = form.closest(".fz-ask");
        var input = form.querySelector(".fz-ask-input");
        var text = input.value.trim().slice(0, 300);
        if (!text || !data) { return; }
        input.value = "";
        if (/[؀-ۿ]/.test(text) && lang !== "ur") {
            lang = "ur";
            box.querySelector(".fz-ask-lang").textContent = "English";
            box.querySelector(".fz-ask-panel").setAttribute("dir", "rtl");
            input.setAttribute("placeholder", TEXT.ur.placeholder);
        }
        bubble(box, "user", text);
        var match = find(text);
        bubble(box, "bot", match ? match.a[lang] : TEXT[lang].none);
        mainChips(box);
    });
})();
