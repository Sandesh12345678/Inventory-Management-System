(function () {
    "use strict";

    // Progress bars keep inline presentation values out of templates.
    document.querySelectorAll("[data-progress]").forEach(function (bar) {
        const value = parseFloat(bar.getAttribute("data-progress"));
        bar.style.setProperty("--progress", String(Math.max(0, Math.min(100, isNaN(value) ? 0 : value))) + "%");
    });

    document.querySelectorAll("[data-print]").forEach(function (button) {
        button.addEventListener("click", function () {
            window.print();
        });
    });

    // Mobile sidebar drawer
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    const menuBtn = document.getElementById("menu-toggle");

    function setDrawer(open) {
        if (!sidebar || !backdrop) return;
        sidebar.classList.toggle("open", open);
        backdrop.classList.toggle("open", open);
        if (menuBtn) menuBtn.setAttribute("aria-expanded", String(open));
    }

    if (menuBtn) {
        menuBtn.addEventListener("click", function () {
            setDrawer(!sidebar.classList.contains("open"));
        });
    }
    if (backdrop) {
        backdrop.addEventListener("click", function () {
            setDrawer(false);
        });
    }

    // Dismissible flash messages (auto-hide success/info after 5.5s)
    document.querySelectorAll(".message").forEach(function (msg) {
        const closeBtn = msg.querySelector(".message-close");
        if (closeBtn) {
            closeBtn.addEventListener("click", function () {
                msg.remove();
            });
        }
        if (!msg.classList.contains("error") && !msg.classList.contains("warning")) {
            window.setTimeout(function () {
                if (msg.parentElement) {
                    msg.style.opacity = "0";
                    msg.style.transition = "opacity 0.25s ease";
                    window.setTimeout(function () { msg.remove(); }, 260);
                }
            }, 5500);
        }
    });

    // Global keyboard shortcuts: '/' focuses search, 'Escape' closes drawer
    document.addEventListener("keydown", function (e) {
        if (e.key === "Escape") {
            setDrawer(false);
            return;
        }
        if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey) {
            const tag = (document.activeElement && document.activeElement.tagName) || "";
            if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
            const search = document.querySelector("input[type='search']");
            if (search) {
                e.preventDefault();
                search.focus();
                search.select();
            }
        }
    });

    // Confirmation guard for destructive forms
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
        form.addEventListener("submit", function (e) {
            if (!window.confirm(form.getAttribute("data-confirm"))) {
                e.preventDefault();
            }
        });
    });

    // KPI count-up micro-animation (respects reduced motion)
    const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!reduceMotion) {
        document.querySelectorAll("[data-count-up]").forEach(function (el) {
            const target = parseInt(el.textContent.replace(/[^0-9-]/g, ""), 10);
            if (isNaN(target) || target <= 0 || target > 1000000) return;
            const duration = 420;
            const start = performance.now();
            function tick(now) {
                const p = Math.min(1, (now - start) / duration);
                const eased = 1 - Math.pow(1 - p, 3);
                el.textContent = String(Math.round(target * eased));
                if (p < 1) requestAnimationFrame(tick);
                else el.textContent = String(target);
            }
            requestAnimationFrame(tick);
        });
    }

    // Quick movement form: dim irrelevant fields based on IN / OUT / RETURN
    const movementSelect = document.getElementById("id_movement_type");
    if (movementSelect) {
        const supplierField = document.getElementById("id_supplier")?.closest(".field");
        const fromField = document.getElementById("id_from_location")?.closest(".field");
        const toField = document.getElementById("id_to_location")?.closest(".field");

        function syncMovementFields() {
            const val = movementSelect.value;
            if (supplierField) supplierField.classList.toggle("is-dimmed", val === "OUT");
            if (fromField) fromField.classList.toggle("is-dimmed", val === "IN" || val === "RETURN");
            if (toField) toField.classList.toggle("is-dimmed", val === "OUT");
        }
        movementSelect.addEventListener("change", syncMovementFields);
        syncMovementFields();
    }

    // Dynamic line-item formset editor (used by receipt_form and order_form)
    const formsetWrap = document.querySelector("[data-line-items]");
    if (formsetWrap) {
        const addBtn = formsetWrap.querySelector("[data-add-line]");
        const body = formsetWrap.querySelector("[data-line-body]");
        const tpl = document.getElementById("empty-form-template");
        const totalInput = formsetWrap.querySelector("input[name$='-TOTAL_FORMS']");
        const grandTotalEl = formsetWrap.querySelector("[data-grand-total]");
        const totalUnitsEl = formsetWrap.querySelector("[data-total-units]");

        function updateTotals() {
            let grand = 0;
            let units = 0;
            body.querySelectorAll(".line-item-row").forEach(function (row) {
                const del = row.querySelector("input[type='checkbox'][name$='-DELETE']");
                const isDeleted = del && del.checked;
                row.classList.toggle("marked-delete", Boolean(isDeleted));
                const qtyInput = row.querySelector("input[name$='-quantity'], input[name$='-quantity_requested']");
                const priceInput = row.querySelector("input[name$='-unit_cost'], input[name$='-unit_price']");
                const totalCell = row.querySelector("[data-line-total]");
                const qty = parseFloat(qtyInput && qtyInput.value) || 0;
                const price = parseFloat(priceInput && priceInput.value) || 0;
                const line = qty * price;
                if (totalCell) totalCell.textContent = "$" + line.toFixed(2);
                if (!isDeleted) {
                    units += qty;
                    grand += line;
                }
            });
            if (grandTotalEl) grandTotalEl.textContent = "$" + grand.toFixed(2);
            if (totalUnitsEl) totalUnitsEl.textContent = String(units);
        }

        if (addBtn && tpl && totalInput && body) {
            addBtn.addEventListener("click", function () {
                const index = parseInt(totalInput.value, 10);
                const html = tpl.innerHTML.replaceAll("__prefix__", String(index));
                body.insertAdjacentHTML("beforeend", html);
                totalInput.value = String(index + 1);
                updateTotals();
            });
        }

        body.addEventListener("input", updateTotals);
        body.addEventListener("change", updateTotals);
        updateTotals();
    }
})();
