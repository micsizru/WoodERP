/**
 * WoodERP – Ortak Excel / PDF Dışa & İçe Aktarma Yardımcıları (Tarayıcı Taraflı)
 * PythonAnywhere tek worker yükünü artırmadan ExcelJS / html2pdf.js kullanır.
 */
(function () {
    "use strict";

    const csrfToken = () =>
        document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

    const notify = (type, msg) => {
        if (typeof window.showToast === "function") {
            window.showToast(type, msg);
        }
    };

    const t = (key, params) => (typeof window.t === "function" ? window.t(key, params) : key);

    function setBtnLoading(btn, loading) {
        if (!btn) return;
        if (loading) {
            btn.dataset.origHtml = btn.innerHTML;
            btn.disabled = true;
            btn.innerHTML = `<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>${t("js.preparing")}`;
        } else {
            if (btn.dataset.origHtml) btn.innerHTML = btn.dataset.origHtml;
            btn.disabled = false;
        }
    }

    function saveBlob(buffer, filename) {
        const blob = new Blob([buffer], {
            type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        });
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.URL.revokeObjectURL(url);
    }

    function styleHeaderRow(ws) {
        const row = ws.getRow(1);
        row.height = 24;
        row.eachCell((cell) => {
            cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FF1B5E20" } };
            cell.font = { bold: true, color: { argb: "FFFFFFFF" }, size: 11 };
            cell.alignment = { vertical: "middle", horizontal: "center" };
        });
    }

    function fisExcelColumns() {
        return [
            { header: t("excel.col_fis_no"), key: "Fiş No", width: 18 },
            { header: t("excel.col_date"), key: "Tarih", width: 14 },
            { header: t("excel.col_cari"), key: "Sevk Eden Cari", width: 28 },
            { header: t("excel.col_fabrika"), key: "Fabrika", width: 28 },
            { header: t("excel.col_shipping_fis_no"), key: "Sevkiyat Fiş No", width: 18 },
            { header: t("excel.col_plate"), key: "Plaka No", width: 14 },
            { header: t("excel.col_wood_type"), key: "Ağaç Cinsi", width: 22 },
            { header: t("excel.col_diameter"), key: "Çap", width: 13 },
            { header: t("excel.col_quantity"), key: "Miktar", width: 12 },
            { header: t("excel.col_unit"), key: "Birim", width: 10 },
            { header: t("excel.col_unit_price"), key: "Birim Fiyat", width: 14 },
            { header: t("excel.col_total_amount"), key: "Toplam Tutar", width: 15 },
        ];
    }

    async function buildAndSaveWorkbook(sheetName, columns, rows, filename) {
        const wb = new ExcelJS.Workbook();
        const ws = wb.addWorksheet(sheetName, { views: [{ state: "frozen", ySplit: 1 }] });
        ws.columns = columns;
        ws.addRows(rows);
        styleHeaderRow(ws);
        ws.eachRow((row, rowNumber) => {
            if (rowNumber > 1) {
                row.eachCell((cell) => {
                    if (rowNumber % 2 === 0) {
                        cell.fill = { type: "pattern", pattern: "solid", fgColor: { argb: "FFF5F5F0" } };
                    }
                    if (typeof cell.value === "number") {
                        cell.numFmt = "#,##0.00";
                    }
                });
            }
        });
        ws.autoFilter = {
            from: { row: 1, column: 1 },
            to: { row: 1, column: columns.length },
        };
        const buf = await wb.xlsx.writeBuffer();
        saveBlob(buf, filename);
    }

    async function downloadFisExcel(url, btn) {
        setBtnLoading(btn, true);
        try {
            const res = await fetch(url);
            if (!res.ok) throw new Error("HTTP " + res.status);
            const result = await res.json();
            await buildAndSaveWorkbook(
                t("excel.sheet_fis_detail"),
                fisExcelColumns(),
                result.data || [],
                result.filename || "Fis.xlsx"
            );
            notify("success", t("js.excel_ready"));
        } catch (_) {
            notify("danger", t("js.excel_download_error"));
        } finally {
            setBtnLoading(btn, false);
        }
    }

    async function downloadSelectedFisExcel(url, ids, btn) {
        if (!ids || !ids.length) {
            notify("warning", t("js.select_at_least_one"));
            return;
        }
        setBtnLoading(btn, true);
        try {
            const res = await fetch(url, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken(),
                },
                body: JSON.stringify({ ids }),
            });
            const result = await res.json();
            if (!res.ok) throw new Error(result.mesaj || "HTTP " + res.status);
            await buildAndSaveWorkbook(
                t("excel.sheet_shipment_report"),
                fisExcelColumns(),
                result.data || [],
                result.filename || "WoodERP_Secili_Fisler.xlsx"
            );
            notify("success", t("js.excel_ready"));
        } catch (_) {
            notify("danger", t("js.excel_download_error"));
        } finally {
            setBtnLoading(btn, false);
        }
    }

    async function downloadFisPdf(url, filename, btn) {
        setBtnLoading(btn, true);
        try {
            const res = await fetch(url);
            if (!res.ok) throw new Error("HTTP " + res.status);
            const html = await res.text();
            const container = document.getElementById("pdf-render-area");
            if (!container) throw new Error("pdf container missing");
            container.innerHTML = html;
            const element = container.querySelector("#fis-pdf-container") || container;
            await html2pdf()
                .set({
                    margin: 0.5,
                    filename: (filename || "Fis") + ".pdf",
                    image: { type: "jpeg", quality: 0.98 },
                    html2canvas: { scale: 2.5 },
                    jsPDF: { unit: "in", format: "a4", orientation: "portrait" },
                })
                .from(element)
                .save();
            container.innerHTML = "";
        } catch (_) {
            notify("danger", t("js.pdf_download_error"));
        } finally {
            setBtnLoading(btn, false);
        }
    }

    async function downloadGenericExcel(url, sheetName, btn) {
        setBtnLoading(btn, true);
        try {
            const res = await fetch(url);
            if (!res.ok) throw new Error("HTTP " + res.status);
            const result = await res.json();
            const rows = result.data || [];
            if (!rows.length) {
                notify("info", t("js.no_report_records"));
                return;
            }
            const keys = Object.keys(rows[0]);
            const cols = keys.map((k) => ({
                header: k,
                key: k,
                width: Math.min(36, Math.max(14, k.length + 6)),
            }));
            await buildAndSaveWorkbook(sheetName, cols, rows, result.filename || "WoodERP.xlsx");
            notify("success", t("js.excel_ready"));
        } catch (_) {
            notify("danger", t("js.excel_download_error"));
        } finally {
            setBtnLoading(btn, false);
        }
    }

    async function downloadTemplate(filename, sheetName, headers, sampleRows) {
        try {
            const wb = new ExcelJS.Workbook();
            const ws = wb.addWorksheet(sheetName);
            ws.columns = headers.map((h) => ({ header: h, key: h, width: Math.max(18, h.length + 6) }));
            if (Array.isArray(sampleRows)) ws.addRows(sampleRows);
            styleHeaderRow(ws);
            const buf = await wb.xlsx.writeBuffer();
            saveBlob(buf, filename);
        } catch (_) {
            notify("danger", t("js.excel_download_error"));
        }
    }

    async function readSpreadsheetRows(file, headerAliases) {
        const lowerName = (file.name || "").toLowerCase();
        const normalize = (s) =>
            String(s ?? "")
                .trim()
                .toLocaleLowerCase("tr")
                .replace(/[\s_-]+/g, "");

        const mapHeader = (raw) => {
            const n = normalize(raw);
            for (const [targetKey, aliases] of Object.entries(headerAliases)) {
                if (aliases.some((a) => normalize(a) === n)) return targetKey;
            }
            return null;
        };

        if (lowerName.endsWith(".csv")) {
            const text = await file.text();
            const lines = text.split(/\r?\n/).filter((l) => l.trim());
            if (lines.length < 2) return [];
            const sep = lines[0].includes(";") ? ";" : ",";
            const headers = lines[0].split(sep).map((h) => mapHeader(h.replace(/^"|"$/g, "")));
            const out = [];
            for (let i = 1; i < lines.length; i++) {
                const cols = lines[i].split(sep).map((c) => c.trim().replace(/^"|"$/g, ""));
                const obj = {};
                headers.forEach((key, idx) => {
                    if (key) obj[key] = cols[idx] ?? "";
                });
                if (Object.values(obj).some((v) => String(v).trim() !== "")) out.push(obj);
            }
            return out;
        }

        const wb = new ExcelJS.Workbook();
        const buf = await file.arrayBuffer();
        await wb.xlsx.load(buf);
        const ws = wb.worksheets[0];
        if (!ws) return [];

        const headers = [];
        ws.getRow(1).eachCell({ includeEmpty: true }, (cell, colNumber) => {
            headers[colNumber] = mapHeader(cell.text);
        });

        const out = [];
        ws.eachRow((row, rowNumber) => {
            if (rowNumber === 1) return;
            const obj = {};
            let hasAny = false;
            headers.forEach((key, colNumber) => {
                if (!key) return;
                const rawVal = row.getCell(colNumber).value;
                const val =
                    rawVal && typeof rawVal === "object" && "text" in rawVal
                        ? rawVal.text
                        : rawVal && typeof rawVal === "object" && "result" in rawVal
                        ? rawVal.result
                        : rawVal ?? "";
                const strVal = String(val).trim();
                if (strVal !== "") hasAny = true;
                obj[key] = strVal;
            });
            if (hasAny) out.push(obj);
        });
        return out;
    }

    // Delegated click handlers for .js-fis-excel, .js-fis-pdf, .js-generic-excel
    document.addEventListener("click", function (e) {
        const pdfBtn = e.target.closest(".js-fis-pdf");
        if (pdfBtn) {
            e.preventDefault();
            downloadFisPdf(pdfBtn.dataset.url, pdfBtn.dataset.filename, pdfBtn);
            return;
        }
        const excelBtn = e.target.closest(".js-fis-excel");
        if (excelBtn) {
            e.preventDefault();
            downloadFisExcel(excelBtn.dataset.url, excelBtn);
            return;
        }
        const genBtn = e.target.closest(".js-generic-excel");
        if (genBtn) {
            e.preventDefault();
            downloadGenericExcel(genBtn.dataset.url, genBtn.dataset.sheet || "WoodERP", genBtn);
        }
    });

    window.WoodExports = {
        downloadFisExcel,
        downloadSelectedFisExcel,
        downloadFisPdf,
        downloadGenericExcel,
        downloadTemplate,
        readSpreadsheetRows,
    };
})();
