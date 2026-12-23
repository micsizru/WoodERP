/* WoodERP – Report Builder Studio (Always-Visible QS Chips + Live Summary + Export) */
(function () {
    "use strict";

    const CFG = window.REPORT_CFG || {};
    const MONTH_NAMES = (window.I18N && window.I18N.months) || [
        "", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
        "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"
    ];

    let liveExportQs = CFG.exportQs || "";
    let lastSampleRows = [];
    let lastTotalRows = 0;
    let summaryTimer = null;
    let summaryAbort = null;
    let multiSelects = [];

    function escapeHtml(val) {
        return String(val ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function fmtNum(val) {
        return Number(val || 0).toLocaleString("en-US", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    }

    function durumGoster(tip, mesaj) {
        const el = document.getElementById("raporDurum");
        if (!el) return;
        el.className = `alert alert-${tip} alert-dismissible fade show mb-3`;
        el.innerHTML = `${escapeHtml(mesaj)}<button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>`;
    }

    function durumTemizle() {
        const el = document.getElementById("raporDurum");
        if (!el) return;
        el.className = "alert d-none mb-3";
        el.innerHTML = "";
    }

    /* ─── Always-Visible Multi-Select Chip Component ─── */
    class ChipMultiSelect {
        constructor(root, onChange) {
            this.root = root;
            this.name = root.dataset.name;
            this.placeholder = root.dataset.placeholder || "";
            this.searchPlaceholder = root.dataset.searchPlaceholder || "";
            this.emptyText = root.dataset.emptyText || "";
            this.onChange = onChange;
            this.options = JSON.parse(root.dataset.options || "[]");
            this.selected = new Set(JSON.parse(root.dataset.selected || "[]"));
            this.isOpen = false;
            this.renderShell();
            this.renderSelection(false);
            this.renderOptions("");
            this.bindEvents();
        }

        renderShell() {
            this.root.innerHTML = `
                <div class="qs-ms-control" role="combobox" aria-expanded="false" tabindex="0">
                    <div class="qs-ms-values"></div>
                    <i class="bi bi-chevron-down qs-ms-caret" aria-hidden="true"></i>
                </div>
                <div class="qs-ms-menu d-none">
                    <div class="qs-ms-search-wrap">
                        <i class="bi bi-search text-muted" aria-hidden="true"></i>
                        <input type="text" class="qs-ms-search" placeholder="${escapeHtml(this.searchPlaceholder)}" autocomplete="off">
                    </div>
                    <div class="qs-ms-list"></div>
                </div>
            `;
            this.control = this.root.querySelector(".qs-ms-control");
            this.valuesEl = this.root.querySelector(".qs-ms-values");
            this.menu = this.root.querySelector(".qs-ms-menu");
            this.searchInput = this.root.querySelector(".qs-ms-search");
            this.listEl = this.root.querySelector(".qs-ms-list");
        }

        getLabel(val) {
            const opt = this.options.find(o => o.value === val);
            return opt ? opt.label : val;
        }

        renderSelection(notify = true) {
            if (this.selected.size === 0) {
                this.valuesEl.innerHTML = `<span class="qs-ms-placeholder">${escapeHtml(this.placeholder)}</span>`;
            } else {
                this.valuesEl.innerHTML = Array.from(this.selected).map(val => {
                    const label = this.getLabel(val);
                    return `<span class="qs-chip">${escapeHtml(label)}<button type="button" class="qs-chip-x" data-remove="${escapeHtml(val)}" aria-label="${escapeHtml(label)}">&times;</button></span>`;
                }).join("");
            }
            if (notify && typeof this.onChange === "function") this.onChange();
        }

        renderOptions(query) {
            const q = (query || "").trim().toLocaleLowerCase("tr");
            const filtered = q
                ? this.options.filter(o =>
                    o.label.toLocaleLowerCase("tr").includes(q) ||
                    o.value.toLocaleLowerCase("tr").includes(q)
                )
                : this.options;
            if (filtered.length === 0) {
                this.listEl.innerHTML = `<div class="qs-ms-empty">${escapeHtml(this.emptyText)}</div>`;
                return;
            }
            this.listEl.innerHTML = filtered.map(opt => {
                const checked = this.selected.has(opt.value);
                return `
                    <button type="button" class="qs-ms-option ${checked ? "selected" : ""}" data-value="${escapeHtml(opt.value)}">
                        <span class="qs-ms-check" aria-hidden="true">${checked ? '<i class="bi bi-check-lg"></i>' : ""}</span>
                        <span class="text-truncate">${escapeHtml(opt.label)}</span>
                    </button>
                `;
            }).join("");
        }

        open() {
            document.querySelectorAll(".qs-ms.open").forEach(el => {
                if (el !== this.root && el._msInstance) el._msInstance.close();
            });
            this.isOpen = true;
            this.root.classList.add("open");
            this.menu.classList.remove("d-none");
            this.control.setAttribute("aria-expanded", "true");
            this.searchInput.value = "";
            this.renderOptions("");
            setTimeout(() => this.searchInput.focus(), 20);
        }

        close() {
            this.isOpen = false;
            this.root.classList.remove("open");
            this.menu.classList.add("d-none");
            this.control.setAttribute("aria-expanded", "false");
        }

        toggle(val) {
            if (this.selected.has(val)) this.selected.delete(val);
            else this.selected.add(val);
            this.renderSelection(true);
            this.renderOptions(this.searchInput.value);
        }

        clear(notify = false) {
            this.selected.clear();
            this.renderSelection(notify);
            this.renderOptions(this.searchInput.value);
        }

        bindEvents() {
            this.root._msInstance = this;
            this.control.addEventListener("click", (e) => {
                const rm = e.target.closest("[data-remove]");
                if (rm) {
                    e.stopPropagation();
                    this.selected.delete(rm.dataset.remove);
                    this.renderSelection(true);
                    this.renderOptions(this.searchInput.value);
                    return;
                }
                if (this.isOpen) this.close();
                else this.open();
            });

            this.control.addEventListener("keydown", (e) => {
                if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    if (this.isOpen) this.close();
                    else this.open();
                } else if (e.key === "Escape") {
                    this.close();
                }
            });

            this.searchInput.addEventListener("input", () => {
                this.renderOptions(this.searchInput.value);
            });

            this.searchInput.addEventListener("keydown", (e) => {
                if (e.key === "Escape") {
                    e.stopPropagation();
                    this.close();
                } else if (e.key === "Enter") {
                    e.preventDefault();
                }
            });

            this.listEl.addEventListener("click", (e) => {
                const btn = e.target.closest(".qs-ms-option");
                if (!btn) return;
                this.toggle(btn.dataset.value);
            });
        }
    }

    /* ─── Period Selector Logic ─── */
    function updateWeekOptions(preferredWeek) {
        const yilEl = document.getElementById("rbHaftaYil");
        const ayEl = document.getElementById("rbHaftaAy");
        const select = document.getElementById("rbHaftaNo");
        if (!yilEl || !ayEl || !select) return;

        const yil = parseInt(yilEl.value, 10);
        const ay = parseInt(ayEl.value, 10);
        select.innerHTML = "";

        const ayinIlkGunu = new Date(yil, ay - 1, 1);
        const sonGun = new Date(yil, ay, 0).getDate();
        const ilkGunHaftaIci = ayinIlkGunu.getDay();
        const ilkPazaraKadar = ilkGunHaftaIci === 0 ? 0 : 7 - ilkGunHaftaIci;

        let haftaNo = 1;
        let bas = 1;
        let bit = Math.min(1 + ilkPazaraKadar, sonGun);

        while (bas <= sonGun) {
            const opt = document.createElement("option");
            opt.value = String(haftaNo);
            opt.textContent = window.t("js.week_option", {
                week: haftaNo,
                start: bas,
                month: MONTH_NAMES[ay],
                end: bit
            });
            if (preferredWeek && String(haftaNo) === String(preferredWeek)) {
                opt.selected = true;
            }
            select.appendChild(opt);
            haftaNo++;
            bas = bit + 1;
            bit = Math.min(bas + 6, sonGun);
        }
    }

    function setPeriodMode(mode) {
        const modeInput = document.getElementById("rbPeriodMode");
        if (modeInput) modeInput.value = mode;
        document.querySelectorAll("[data-period-btn]").forEach(btn => {
            const isActive = btn.dataset.periodBtn === mode;
            btn.classList.toggle("active", isActive);
            btn.setAttribute("aria-pressed", isActive ? "true" : "false");
        });
        document.querySelectorAll("[data-period-pane]").forEach(pane => {
            pane.classList.toggle("d-none", pane.dataset.periodPane !== mode);
        });
    }

    function buildQueryString() {
        const params = new URLSearchParams();
        const mode = (document.getElementById("rbPeriodMode") || {}).value || "tumu";
        if (mode && mode !== "tumu") {
            if (mode === "yil") {
                params.set("filtre", `yil_${document.getElementById("rbYil").value}`);
            } else if (mode === "ay") {
                const y = document.getElementById("rbAyYil").value;
                const a = String(document.getElementById("rbAy").value).padStart(2, "0");
                params.set("filtre", `ay_${y}_${a}`);
            } else if (mode === "hafta") {
                const y = document.getElementById("rbHaftaYil").value;
                const a = String(document.getElementById("rbHaftaAy").value).padStart(2, "0");
                const h = document.getElementById("rbHaftaNo").value || "1";
                params.set("filtre", `hafta_${y}_${a}_${h}`);
            } else if (mode === "ozel") {
                const bas = (document.getElementById("rbBaslangic") || {}).value || "";
                const bit = (document.getElementById("rbBitis") || {}).value || "";
                if (!bas || !bit) return { error: window.t("js.select_both_dates") };
                if (bas > bit) return { error: window.t("js.start_after_end") };
                params.set("filtre", "ozel");
                params.set("baslangic", bas);
                params.set("bitis", bit);
            } else {
                params.set("filtre", mode);
            }
        }

        multiSelects.forEach(ms => {
            ms.selected.forEach(val => params.append(ms.name, val));
        });

        const durum = (document.getElementById("rbStokDurumu") || {}).value || "";
        if (durum) params.set("stok_durumu", durum);

        const minT = ((document.getElementById("rbMinTutar") || {}).value || "").trim();
        const maxT = ((document.getElementById("rbMaxTutar") || {}).value || "").trim();
        if (minT) params.set("min_tutar", minT);
        if (maxT) params.set("max_tutar", maxT);

        const plaka = ((document.getElementById("rbPlaka") || {}).value || "").trim();
        if (plaka) params.set("plaka", plaka);

        const q = ((document.getElementById("rbQuery") || {}).value || "").trim();
        if (q) params.set("q", q);

        const sort = (document.getElementById("rbSortSelect") || {}).value || "date_desc";
        if (sort && sort !== "date_desc") params.set("sort", sort);

        return { qs: params.toString(), hasQuery: Boolean(q) };
    }

    /* ─── Live Summary Refresh ─── */
    function renderSummary(data) {
        liveExportQs = data.export_qs || "";
        lastSampleRows = Array.isArray(data.sample_rows) ? data.sample_rows : [];
        lastTotalRows = Number(data.total_rows || 0);

        const periodEl = document.getElementById("rbPeriodLabel");
        if (periodEl) periodEl.textContent = data.period_label || "";

        const badge = document.getElementById("rbStatusBadge");
        if (badge) {
            badge.textContent = lastTotalRows > 0 ? CFG.statusReady : CFG.statusEmpty;
            badge.classList.toggle("empty", lastTotalRows === 0);
        }

        const countBadge = document.getElementById("rbActiveCountBadge");
        if (countBadge) countBadge.textContent = String(data.active_filter_count || 0);

        const clearBtn = document.getElementById("rbClearAllBtn");
        if (clearBtn) {
            const hasAny = (data.active_filter_count || 0) > 0 || (data.chip_labels || []).length > 0;
            clearBtn.classList.toggle("d-none", !hasAny);
        }

        const chipsWrap = document.getElementById("rbScopeChips");
        if (chipsWrap) {
            const labels = data.chip_labels || [];
            if (labels.length === 0) {
                chipsWrap.innerHTML = `<span class="rb-scope-chip rb-scope-all">${escapeHtml(CFG.scopeAllText || "")}</span>`;
            } else {
                chipsWrap.innerHTML = labels.map(l => `<span class="rb-scope-chip">${escapeHtml(l)}</span>`).join("");
            }
        }

        const gt = document.getElementById("rbGrandTotal");
        if (gt) gt.textContent = `${fmtNum(data.grand_total)} ₺`;
        const tf = document.getElementById("rbTotalFis");
        if (tf) tf.textContent = String(data.total_fis || 0);
        const tr = document.getElementById("rbTotalRows");
        if (tr) tr.textContent = String(lastTotalRows);

        const unitWrap = document.getElementById("rbUnitTotals");
        if (unitWrap) {
            const units = data.unit_totals || [];
            if (units.length === 0) {
                unitWrap.innerHTML = `<span class="small text-muted">—</span>`;
            } else {
                unitWrap.innerHTML = units.map(u =>
                    `<span class="badge bg-success-subtle text-success-emphasis border border-success-subtle px-2 py-1 fw-semibold">${fmtNum(u.miktar)} ${escapeHtml(u.label)}</span>`
                ).join("");
            }
        }

        const disabled = lastTotalRows === 0;
        ["rbExcelBtn", "rbPdfBtn", "rbPreviewBtn"].forEach(id => {
            const b = document.getElementById(id);
            if (b) b.disabled = disabled;
        });
    }

    function scheduleSummaryRefresh() {
        clearTimeout(summaryTimer);
        summaryTimer = setTimeout(async () => {
            const resObj = buildQueryString();
            if (resObj.error) {
                durumGoster("warning", resObj.error);
                return;
            }
            durumTemizle();
            const qs = resObj.qs;
            const nextUrl = qs ? `${CFG.pageUrl}?${qs}` : CFG.pageUrl;
            window.history.replaceState(null, "", nextUrl);

            if (summaryAbort) summaryAbort.abort();
            summaryAbort = new AbortController();

            const card = document.querySelector(".rb-output-card");
            if (card) card.classList.add("is-loading");
            try {
                const url = qs ? `${CFG.summaryUrl}?${qs}` : CFG.summaryUrl;
                const resp = await fetch(url, { signal: summaryAbort.signal });
                const data = await resp.json();
                if (!resp.ok) {
                    durumGoster("warning", data.mesaj || window.t("js.server_error"));
                    return;
                }
                renderSummary(data);
            } catch (err) {
                if (err && err.name === "AbortError") return;
                durumGoster("danger", window.t("js.connection_error"));
            } finally {
                if (card) card.classList.remove("is-loading");
            }
        }, 180);
    }

    /* ─── Optional Sample Preview Modal ─── */
    async function openSamplePreview() {
        const resObj = buildQueryString();
        if (resObj.error) {
            durumGoster("warning", resObj.error);
            return;
        }
        const qs = resObj.qs;
        try {
            const url = qs ? `${CFG.summaryUrl}?${qs}` : CFG.summaryUrl;
            const resp = await fetch(url);
            const data = await resp.json();
            if (resp.ok) renderSummary(data);
        } catch (_) {
            // fallback to last fetched sample rows
        }

        const tbody = document.getElementById("rbPreviewTableBody");
        const note = document.getElementById("rbPreviewNote");
        if (tbody) {
            tbody.innerHTML = lastSampleRows.map(r => `
                <tr>
                    <td><span class="erp-doc-pill">${escapeHtml(r.doc_no)}</span></td>
                    <td class="text-nowrap">${escapeHtml(r.tarih)}</td>
                    <td>${escapeHtml(r.cari)}</td>
                    <td>${escapeHtml(r.fabrika)}</td>
                    <td>${escapeHtml(r.agac_cinsi)}</td>
                    <td class="text-end text-nowrap">${fmtNum(r.miktar)} ${escapeHtml(r.birim)}</td>
                    <td class="text-end text-nowrap fw-bold">${fmtNum(r.toplam_tutar)} ₺</td>
                </tr>
            `).join("");
        }
        if (note) {
            note.textContent = (CFG.previewNoteTpl || "")
                .replaceAll("{shown}", String(lastSampleRows.length))
                .replaceAll("{total}", String(lastTotalRows));
        }
        const modalEl = document.getElementById("rbPreviewModal");
        if (modalEl) bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }

    /* ─── Export (ExcelJS / html2pdf.js) ─── */
    window.raporExport = function (btn, format) {
        durumTemizle();
        const resObj = buildQueryString();
        if (resObj.error) {
            durumGoster("warning", resObj.error);
            return;
        }
        const qs = resObj.qs || liveExportQs;
        const baseUrl = format === "pdf" ? CFG.pdfUrl : CFG.excelUrl;
        const url = qs ? `${baseUrl}?${qs}` : baseUrl;
        if (format === "excel") indirExcelJS(url, btn);
        else {
            if (lastTotalRows > 500 && typeof window.globalConfirm === "function") {
                window.globalConfirm(
                    window.t("js.pdf_large_title"),
                    window.t("js.pdf_large_msg", { count: lastTotalRows }),
                    () => indirPDFJS(url, btn, `WoodERP_Rapor_${new Date().toISOString().slice(0, 10)}.pdf`)
                );
                return;
            }
            indirPDFJS(url, btn, `WoodERP_Rapor_${new Date().toISOString().slice(0, 10)}.pdf`);
        }
    };

    async function indirPDFJS(url, btn, pdfFilename) {
        const originalHtml = btn ? btn.innerHTML : "";
        if (btn) {
            btn.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>${escapeHtml(window.t("js.preparing"))}`;
            btn.disabled = true;
        }
        try {
            const response = await fetch(url);
            if (!response.ok) throw new Error(window.t("js.server_error") + ": " + response.status);
            const html = await response.text();
            const container = document.getElementById("pdf-render-area");
            container.innerHTML = html;
            const element = container.querySelector("#rapor-pdf-container") || container;
            await html2pdf().set({
                margin: 0.4,
                filename: pdfFilename || "WoodERP_Rapor.pdf",
                image: { type: "jpeg", quality: 0.98 },
                html2canvas: { scale: 2.5 },
                jsPDF: { unit: "in", format: "a4", orientation: "landscape" },
                pagebreak: { mode: ["css", "legacy"] }
            }).from(element).save();
            container.innerHTML = "";
        } catch (_) {
            durumGoster("danger", window.t("js.pdf_create_error"));
        } finally {
            if (btn) {
                btn.innerHTML = originalHtml;
                btn.disabled = lastTotalRows === 0;
            }
        }
    }

    async function indirExcelJS(url, btn) {
        const originalHtml = btn ? btn.innerHTML : "";
        if (btn) {
            btn.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>${escapeHtml(window.t("js.preparing"))}`;
            btn.disabled = true;
        }
        try {
            const response = await fetch(url);
            if (!response.ok) throw new Error(window.t("js.server_error") + ": " + response.status);
            const result = await response.json();
            const data = result.data;
            const fileName = result.filename || "WoodERP_Rapor.xlsx";

            if (!data || data.length === 0) {
                durumGoster("info", window.t("js.no_report_records"));
                return;
            }

            const workbook = new ExcelJS.Workbook();
            const worksheet = workbook.addWorksheet(window.t("excel.sheet_shipment_report"), {
                views: [{ state: "frozen", ySplit: 1 }]
            });
            const columns = [
                { header: window.t("excel.col_fis_no"), key: "Fiş No" },
                { header: window.t("excel.col_date"), key: "Tarih" },
                { header: window.t("excel.col_shipping_fis_no"), key: "Sevkiyat Fiş No" },
                { header: window.t("excel.col_cari"), key: "Sevk Eden Cari" },
                { header: window.t("excel.col_fabrika"), key: "Fabrika" },
                { header: window.t("excel.col_plate"), key: "Plaka No" },
                { header: window.t("excel.col_wood_type"), key: "Ağaç Cinsi" },
                { header: window.t("excel.col_diameter"), key: "Çap" },
                { header: window.t("excel.col_quantity"), key: "Miktar" },
                { header: window.t("excel.col_unit"), key: "Birim" },
                { header: window.t("excel.col_unit_price"), key: "Birim Fiyat" },
                { header: window.t("excel.col_total_amount"), key: "Toplam Tutar" }
            ];
            worksheet.columns = columns;
            worksheet.addRows(data);

            const headerRow = worksheet.getRow(1);
            headerRow.height = 25;
            headerRow.eachCell((cell) => {
                cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF1B5E20" } };
                cell.font = { bold: true, color: { argb: "FFFFFFFF" }, size: 11 };
                cell.alignment = { vertical: "middle", horizontal: "center" };
            });

            worksheet.eachRow((row, rowNumber) => {
                if (rowNumber > 1) {
                    row.eachCell((cell) => {
                        if (rowNumber % 2 === 0) {
                            cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFF5F5F0" } };
                        }
                        cell.alignment = { vertical: "middle", horizontal: "center" };
                        if (typeof cell.value === "number") cell.numFmt = "#,##0.00";
                    });
                }
            });

            worksheet.autoFilter = { from: { row: 1, column: 1 }, to: { row: 1, column: columns.length } };
            if (Array.isArray(result.unit_totals) && result.unit_totals.length > 0) {
                const summarySheet = workbook.addWorksheet(CFG.unitTotalsSheetName || "Birim Toplamları");
                summarySheet.columns = [
                    { header: window.t("excel.col_unit"), key: "label", width: 20 },
                    { header: window.t("excel.col_quantity"), key: "miktar", width: 18 }
                ];
                summarySheet.addRows(result.unit_totals);
                summarySheet.addRow({ label: window.t("excel.col_total_amount"), miktar: result.grand_total || 0 });
            }

            worksheet.columns.forEach(column => {
                let maxLength = column.header.length + 5;
                column.eachCell({ includeEmpty: true }, cell => {
                    const len = cell.value ? cell.value.toString().length + 2 : 10;
                    if (len > maxLength) maxLength = len;
                });
                column.width = Math.min(maxLength, 40);
            });

            const buffer = await workbook.xlsx.writeBuffer();
            const blob = new Blob([buffer], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
            const downloadUrl = window.URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = downloadUrl;
            a.download = fileName;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            window.URL.revokeObjectURL(downloadUrl);
        } catch (_) {
            durumGoster("danger", window.t("js.excel_create_error"));
        } finally {
            if (btn) {
                btn.innerHTML = originalHtml;
                btn.disabled = lastTotalRows === 0;
            }
        }
    }

    /* ─── Init ─── */
    document.addEventListener("DOMContentLoaded", function () {
        lastTotalRows = parseInt((document.getElementById("rbTotalRows") || {}).textContent || "0", 10);

        multiSelects = Array.from(document.querySelectorAll(".qs-ms")).map(
            el => new ChipMultiSelect(el, scheduleSummaryRefresh)
        );

        document.addEventListener("click", function (e) {
            if (!e.target.closest(".qs-ms")) {
                multiSelects.forEach(ms => ms.close());
            }
        });

        document.querySelectorAll("[data-period-btn]").forEach(btn => {
            btn.addEventListener("click", function () {
                setPeriodMode(btn.dataset.periodBtn);
                scheduleSummaryRefresh();
            });
        });

        const haftaYil = document.getElementById("rbHaftaYil");
        const haftaAy = document.getElementById("rbHaftaAy");
        if (haftaYil && haftaAy) {
            haftaYil.addEventListener("change", () => {
                updateWeekOptions("1");
                scheduleSummaryRefresh();
            });
            haftaAy.addEventListener("change", () => {
                updateWeekOptions("1");
                scheduleSummaryRefresh();
            });
            updateWeekOptions(CFG.selectedWeek || "1");
        }

        [
            "rbAyYil", "rbAy", "rbHaftaNo", "rbYil",
            "rbBaslangic", "rbBitis", "rbStokDurumu", "rbSortSelect"
        ].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.addEventListener("change", scheduleSummaryRefresh);
        });

        ["rbMinTutar", "rbMaxTutar", "rbPlaka", "rbQuery"].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.addEventListener("input", scheduleSummaryRefresh);
        });

        const form = document.getElementById("raporBuilderForm");
        if (form) {
            form.addEventListener("submit", e => e.preventDefault());
        }

        const clearBtn = document.getElementById("rbClearAllBtn");
        if (clearBtn) {
            clearBtn.addEventListener("click", function () {
                setPeriodMode("tumu");
                multiSelects.forEach(ms => ms.clear(false));
                ["rbStokDurumu", "rbMinTutar", "rbMaxTutar", "rbPlaka", "rbQuery"].forEach(id => {
                    const el = document.getElementById(id);
                    if (el) el.value = "";
                });
                const sortEl = document.getElementById("rbSortSelect");
                if (sortEl) sortEl.value = "date_desc";
                scheduleSummaryRefresh();
            });
        }

        const previewBtn = document.getElementById("rbPreviewBtn");
        if (previewBtn) previewBtn.addEventListener("click", openSamplePreview);
    });
})();
