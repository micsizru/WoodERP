/**
 * WoodERP – Ortak Fiş Oluşturma & Düzenleme Form Modülü (v2.1)
 * - Placeholder varsayılan fiyat doldurma kaldırıldı (gerçek fiyat elle girilir).
 * - Canlı toplam hesaplama barı eklendi.
 * - Mükerrer fiş no için sunucu 409 onayı eklendi.
 * - Onaylı fiş düzenlenirken stok geri alma uyarısı eklendi.
 * - Fiş kopyalama (?kopya=<id>) desteği eklendi.
 */
(function () {
    const configEl = document.getElementById("fis-form-config");
    if (!configEl) return;

    const config = JSON.parse(configEl.textContent);
    const agacCinsleri = config.agacCinsleri || [];
    const capler = config.capler || [];
    const birimler = config.birimler || [];
    const urunVarsayilanlari = config.urunVarsayilanlari || {};
    const submitUrl = config.submitUrl;
    const isEdit = Boolean(config.isEdit);
    const editFisId = config.editFisId || null;
    const mevcutDetaylar = config.mevcutDetaylar || [];
    const initialStockSummary = config.initialStockSummary || { approvedCount: 0, pendingCount: 0, cariKodu: "" };
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

    let kalemSayaci = 0;
    let mevcutStokData = [];
    let dupTimer = null;
    const initialStockSignature = buildStockSignatureFromItems(mevcutDetaylar, initialStockSummary.cariKodu);

    function escapeHtml(val) {
        return String(val ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function t(key, params) {
        return typeof window.t === "function" ? window.t(key, params) : key;
    }

    function tDomain(category, value) {
        return typeof window.tDomain === "function" ? window.tDomain(category, value) : value;
    }

    function buildStockSignatureFromItems(items, cariKodu) {
        const normalized = (items || [])
            .filter((k) => !Boolean(k.stok_disi || k.stok_disi_birak))
            .map((k) => `${k.agac_cinsi}|${k.birim}|${Number(k.miktar || 0).toFixed(4)}`)
            .sort();
        return `${cariKodu || ""}::${normalized.join(";")}`;
    }

    function optionlarOlustur(dizi, secilen, domainCategory) {
        const list = [...dizi];
        if (secilen && !list.includes(secilen)) {
            list.unshift(secilen);
        }
        return list
            .map((item) => {
                const escVal = escapeHtml(item);
                const escLabel = escapeHtml(domainCategory ? tDomain(domainCategory, item) : item);
                const selectedAttr = item === secilen ? "selected" : "";
                return `<option value="${escVal}" ${selectedAttr}>${escLabel}</option>`;
            })
            .join("");
    }

    function formatMoney(val) {
        return Number(val || 0).toLocaleString("tr-TR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        });
    }

    function updateLiveTotals() {
        const satirlar = document.querySelectorAll(".kalem-satiri");
        let grandTotal = 0;
        satirlar.forEach((satir) => {
            const miktar = parseFloat(satir.querySelector(".kalem-miktar")?.value || "0");
            const fiyat = parseFloat(satir.querySelector(".kalem-birim-fiyat")?.value || "0");
            const lineTotal = !isNaN(miktar) && !isNaN(fiyat) && miktar > 0 && fiyat >= 0 ? miktar * fiyat : 0;
            grandTotal += lineTotal;
            const lineEl = satir.querySelector(".kalem-satir-toplam");
            if (lineEl) {
                lineEl.textContent = lineTotal > 0 ? `${formatMoney(lineTotal)} ₺` : "—";
            }
        });
        const totalEl = document.getElementById("fisCanliToplam");
        const countEl = document.getElementById("fisCanliKalemSayisi");
        if (totalEl) totalEl.textContent = `${formatMoney(grandTotal)} ₺`;
        if (countEl) countEl.textContent = String(satirlar.length);
    }

    window.toggleManualInput = function (id) {
        const select = document.getElementById(id + "_select");
        const manual = document.getElementById(id + "_manual");
        if (!select || !manual) return;
        if (select.value === "other") {
            manual.style.display = "block";
            manual.setAttribute("required", "required");
            manual.focus();
        } else {
            manual.style.display = "none";
            manual.removeAttribute("required");
            manual.value = "";
        }
    };

    function checkDuplicateFisNo() {
        const fisNoEl = document.getElementById("sevk_yeri_fis_no");
        const fabSelect = document.getElementById("sevk_yeri_fabrika_select");
        const warnEl = document.getElementById("dupFisWarning");
        if (!fisNoEl || !warnEl) return;

        const val = fisNoEl.value.trim();
        if (val.length < 2) {
            warnEl.classList.add("d-none");
            warnEl.textContent = "";
            return;
        }
        const fabCode = fabSelect && fabSelect.value && fabSelect.value !== "other" ? fabSelect.value : "";
        let url = `/api/fis_no_kontrol?fis_no=${encodeURIComponent(val)}`;
        if (fabCode) url += `&fabrika_kodu=${encodeURIComponent(fabCode)}`;
        if (editFisId) url += `&exclude_id=${encodeURIComponent(editFisId)}`;

        fetch(url)
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (data && data.duplicate) {
                    warnEl.textContent = t("js.duplicate_fis_warning", {
                        doc_no: data.doc_no,
                        date: data.tarih,
                        cari: data.cari,
                    });
                    warnEl.classList.remove("d-none");
                } else {
                    warnEl.classList.add("d-none");
                    warnEl.textContent = "";
                }
            })
            .catch(() => {});
    }

    window.fetchMevcutStok = function () {
        const cariSelect = document.getElementById("sevk_eden_cari_select");
        if (!cariSelect) return;
        const cariKodu = cariSelect.value;

        if (!cariKodu || cariKodu === "other") {
            mevcutStokData = [];
            tumStokBilgileriniGuncelle();
            return;
        }

        fetch(`/api/stok_getir/${encodeURIComponent(cariKodu)}`)
            .then((r) => (r.ok ? r.json() : Promise.reject(new Error("HTTP " + r.status))))
            .then((data) => {
                if (data.durum === "basarili") {
                    mevcutStokData = data.mevcut_stok || [];
                    tumStokBilgileriniGuncelle();
                }
            })
            .catch(() => {
                mevcutStokData = [];
                tumStokBilgileriniGuncelle();
            });
    };

    window.urunSecildi = function (selectEl) {
        window.stokBilgisiGuncelle(selectEl);
        const satir = selectEl.closest(".kalem-satiri");
        if (!satir) return;
        const meta = urunVarsayilanlari[selectEl.value];
        if (!meta) return;

        // Varsayilan birim secilir; placeholder varsayilan fiyat artik otomatik doldurulmaz!
        const birimEl = satir.querySelector(".kalem-birim");
        if (birimEl && meta.default_unit && Array.from(birimEl.options).some((o) => o.value === meta.default_unit)) {
            birimEl.value = meta.default_unit;
        }
    };

    window.stokBilgisiGuncelle = function (selectEl) {
        const satir = selectEl.closest(".kalem-satiri");
        if (!satir) return;
        const bilgiElementi = satir.querySelector(".kalem-stok-bilgi");
        if (!bilgiElementi) return;

        const seciliAgac = selectEl.value;
        const cariSelect = document.getElementById("sevk_eden_cari_select");
        if (!cariSelect || !cariSelect.value || cariSelect.value === "other") {
            bilgiElementi.textContent = "";
            return;
        }

        const eslesenler = mevcutStokData.filter((s) => s.kalem === seciliAgac);
        if (eslesenler.length > 0) {
            const ozet = eslesenler.map((s) => `${s.miktar} ${tDomain("unit", s.birim)}`).join(", ");
            bilgiElementi.className = "text-success fw-bold mt-1 d-block kalem-stok-bilgi";
            bilgiElementi.textContent = t("js.stok_current", { summary: ozet });
        } else {
            bilgiElementi.className = "text-muted mt-1 d-block kalem-stok-bilgi";
            bilgiElementi.textContent = t("js.stok_zero");
        }
    };

    function tumStokBilgileriniGuncelle() {
        document.querySelectorAll(".kalem-agac").forEach((sel) => window.stokBilgisiGuncelle(sel));
    }

    window.kalemEkle = function (varsayilan = null) {
        kalemSayaci++;
        const idNo = kalemSayaci;
        const container = document.getElementById("kalemlerContainer");
        const uyari = document.getElementById("kalemUyari");
        if (uyari) uyari.style.display = "none";

        const dAgac = varsayilan ? varsayilan.agac_cinsi : "";
        const dCap = varsayilan ? varsayilan.cap : "";
        const dMiktar = varsayilan ? varsayilan.miktar : "";
        const dBirim = varsayilan ? varsayilan.birim : "";
        const dFiyat = varsayilan && varsayilan.birim_fiyat !== undefined && varsayilan.birim_fiyat !== null
            ? varsayilan.birim_fiyat
            : "";
        const dStokDisi = varsayilan ? Boolean(varsayilan.stok_disi) : false;

        const div = document.createElement("div");
        div.className = "kalem-satiri";
        div.id = `kalem-${idNo}`;
        div.innerHTML = `
            <span class="kalem-no">${escapeHtml(t("js.item_title", { num: idNo }))}</span>
            <button type="button" class="btn-sil-kalem" onclick="kalemSil(${idNo})" aria-label="${escapeHtml(t("js.delete_row_aria", { num: idNo }))}">
                <i class="bi bi-x-lg" aria-hidden="true"></i> ${escapeHtml(t("js.delete_btn"))}
            </button>
            <div class="row g-2 mt-1">
                <div class="col-12 col-sm-6 col-md-3">
                    <label class="form-label" for="kalem-agac-${idNo}">${escapeHtml(t("js.label_wood_type"))}</label>
                    <select id="kalem-agac-${idNo}" class="form-select kalem-agac" onchange="urunSecildi(this)">${optionlarOlustur(agacCinsleri, dAgac, "wood")}</select>
                    <small class="text-muted mt-1 d-block kalem-stok-bilgi" aria-live="polite"></small>
                </div>
                <div class="col-6 col-md-2">
                    <label class="form-label" for="kalem-cap-${idNo}">${escapeHtml(t("js.label_diameter"))}</label>
                    <select id="kalem-cap-${idNo}" class="form-select kalem-cap">${optionlarOlustur(capler, dCap, "diameter")}</select>
                </div>
                <div class="col-6 col-md-2">
                    <label class="form-label" for="kalem-miktar-${idNo}">${escapeHtml(t("js.label_quantity"))}</label>
                    <input id="kalem-miktar-${idNo}" type="number" class="form-control kalem-miktar" step="0.01" min="0.01" placeholder="0.00" value="${escapeHtml(dMiktar)}">
                </div>
                <div class="col-6 col-md-2">
                    <label class="form-label" for="kalem-birim-${idNo}">${escapeHtml(t("js.label_unit"))}</label>
                    <select id="kalem-birim-${idNo}" class="form-select kalem-birim">${optionlarOlustur(birimler, dBirim, "unit")}</select>
                </div>
                <div class="col-6 col-md-3">
                    <label class="form-label" for="kalem-fiyat-${idNo}">${escapeHtml(t("js.label_unit_price"))}</label>
                    <input id="kalem-fiyat-${idNo}" type="number" class="form-control kalem-birim-fiyat" step="0.01" min="0" placeholder="0.00" value="${escapeHtml(dFiyat)}">
                </div>
                <div class="col-12 mt-1 d-flex flex-wrap justify-content-between align-items-center gap-2">
                    <div class="form-check form-switch mb-0">
                        <input class="form-check-input kalem-stok-disi" type="checkbox" id="stokDisi-${idNo}" ${dStokDisi ? "checked" : ""}>
                        <label class="form-check-label text-muted small" for="stokDisi-${idNo}">
                            ${escapeHtml(t("js.exclude_stock_label"))}
                        </label>
                    </div>
                    <div class="small text-muted">
                        ${escapeHtml(t("js.line_total_label"))}: <strong class="text-success kalem-satir-toplam">—</strong>
                    </div>
                </div>
            </div>
        `;
        container.appendChild(div);
        div.querySelector(".kalem-miktar")?.addEventListener("input", updateLiveTotals);
        div.querySelector(".kalem-birim-fiyat")?.addEventListener("input", updateLiveTotals);

        const agacSelect = div.querySelector(".kalem-agac");
        if (agacSelect) {
            if (!varsayilan) {
                window.urunSecildi(agacSelect);
            } else {
                window.stokBilgisiGuncelle(agacSelect);
            }
        }
        updateLiveTotals();
    };

    window.kalemSil = function (no) {
        const el = document.getElementById(`kalem-${no}`);
        if (el) el.remove();
        if (document.querySelectorAll(".kalem-satiri").length === 0) {
            const uyari = document.getElementById("kalemUyari");
            if (uyari) uyari.style.display = "block";
        }
        updateLiveTotals();
    };

    function modalGoster(basarili, mesaj) {
        const header = document.getElementById("sonucModalHeader");
        const title = document.getElementById("sonucModalTitle");
        const icon = document.getElementById("sonucModalIcon");
        const body = document.getElementById("sonucModalMesaj");
        const footer = document.getElementById("sonucModalFooter");

        if (basarili) {
            header.className = "modal-header bg-success text-white";
            title.textContent = t("js.op_success");
            icon.innerHTML = '<i class="bi bi-check-circle-fill text-success" aria-hidden="true"></i>';
            if (footer) footer.style.display = "flex";
        } else {
            header.className = "modal-header bg-danger text-white";
            title.textContent = t("js.op_error");
            icon.innerHTML = '<i class="bi bi-x-circle-fill text-danger" aria-hidden="true"></i>';
            if (footer) footer.style.display = "none";
        }
        body.textContent = mesaj;
        bootstrap.Modal.getOrCreateInstance(document.getElementById("sonucModal")).show();
    }

    window.formuSifirla = function () {
        ["sevk_eden_cari", "sevk_yeri_fabrika"].forEach((id) => {
            const s = document.getElementById(id + "_select");
            const m = document.getElementById(id + "_manual");
            if (s) s.value = "";
            if (m) {
                m.style.display = "none";
                m.value = "";
            }
        });
        const plaka = document.getElementById("plaka_no");
        const fisNo = document.getElementById("sevk_yeri_fis_no");
        const notes = document.getElementById("fis_notes");
        const warnEl = document.getElementById("dupFisWarning");
        if (plaka) plaka.value = "";
        if (fisNo) fisNo.value = "";
        if (notes) notes.value = "";
        if (warnEl) {
            warnEl.classList.add("d-none");
            warnEl.textContent = "";
        }
        document.getElementById("kalemlerContainer").innerHTML = "";
        const uyari = document.getElementById("kalemUyari");
        if (uyari) uyari.style.display = "block";
        kalemSayaci = 0;
        mevcutStokData = [];
        updateLiveTotals();
    };

    async function sendFisPayload(payload) {
        const btn = document.getElementById("btnKaydet");
        const originalHtml = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${escapeHtml(t("js.saving"))}`;

        try {
            const res = await fetch(submitUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken,
                },
                body: JSON.stringify(payload),
            });

            const contentType = res.headers.get("content-type") || "";
            const data = contentType.includes("application/json") ? await res.json() : null;

            if (res.status === 409 && data && data.duplicate_warning) {
                if (typeof window.globalConfirm === "function") {
                    window.globalConfirm(
                        t("js.duplicate_confirm_title"),
                        data.mesaj,
                        function () {
                            sendFisPayload({ ...payload, confirm_duplicate: true });
                        }
                    );
                } else {
                    modalGoster(false, data.mesaj);
                }
                return;
            }

            if (!res.ok || !data) {
                modalGoster(false, data?.mesaj || t("js.server_error_http", { status: res.status }));
                return;
            }

            if (data.durum === "basarili") {
                const msg = data.doc_no ? `${data.mesaj} (${data.doc_no})` : data.mesaj;
                modalGoster(true, msg);
            } else {
                modalGoster(false, data.mesaj || t("js.op_failed"));
            }
        } catch (err) {
            modalGoster(false, t("js.connection_error"));
        } finally {
            btn.disabled = false;
            btn.innerHTML = originalHtml;
        }
    }

    window.fisKaydet = async function () {
        const tarih = document.getElementById("tarih").value;
        const cariSelect = document.getElementById("sevk_eden_cari_select");
        const cariManual = document.getElementById("sevk_eden_cari_manual");
        const fabrikaSelect = document.getElementById("sevk_yeri_fabrika_select");
        const fabrikaManual = document.getElementById("sevk_yeri_fabrika_manual");
        const plakaNo = document.getElementById("plaka_no").value.trim();
        const sevkYeriFisNo = document.getElementById("sevk_yeri_fis_no").value.trim();
        const notesEl = document.getElementById("fis_notes");
        const notes = notesEl ? notesEl.value.trim() : "";

        let sevkEdenCari = "";
        let cariKodu = null;
        if (cariSelect.value === "other") {
            sevkEdenCari = cariManual.value.trim();
        } else if (cariSelect.value) {
            cariKodu = cariSelect.value;
            sevkEdenCari =
                cariSelect.options[cariSelect.selectedIndex].dataset.adi ||
                cariSelect.options[cariSelect.selectedIndex].text;
        }

        let sevkYeriFabrika = "";
        let fabrikaKodu = null;
        if (fabrikaSelect.value === "other") {
            sevkYeriFabrika = fabrikaManual.value.trim();
        } else if (fabrikaSelect.value) {
            fabrikaKodu = fabrikaSelect.value;
            sevkYeriFabrika =
                fabrikaSelect.options[fabrikaSelect.selectedIndex].dataset.adi ||
                fabrikaSelect.options[fabrikaSelect.selectedIndex].text;
        }

        if (!tarih || !sevkEdenCari || !plakaNo || !sevkYeriFabrika || !sevkYeriFisNo) {
            modalGoster(false, t("js.fill_all_header_fields"));
            return;
        }

        const satirlar = document.querySelectorAll(".kalem-satiri");
        if (satirlar.length === 0) {
            modalGoster(false, t("js.add_at_least_one_item"));
            return;
        }

        const kalemler = [];
        for (const satir of satirlar) {
            const agacCinsi = satir.querySelector(".kalem-agac").value;
            const cap = satir.querySelector(".kalem-cap").value;
            const miktar = parseFloat(satir.querySelector(".kalem-miktar").value);
            const birim = satir.querySelector(".kalem-birim").value;
            const birimFiyat = parseFloat(satir.querySelector(".kalem-birim-fiyat").value);
            const stokDisi = satir.querySelector(".kalem-stok-disi").checked;

            if (isNaN(miktar) || miktar <= 0 || isNaN(birimFiyat) || birimFiyat < 0) {
                modalGoster(false, t("js.invalid_item_numbers"));
                return;
            }

            kalemler.push({
                agac_cinsi: agacCinsi,
                cap: cap,
                miktar: miktar,
                birim: birim,
                birim_fiyat: birimFiyat,
                stok_disi_birak: stokDisi,
            });
        }

        const payload = {
            tarih: tarih,
            sevk_eden_cari: sevkEdenCari,
            cari_kodu: cariKodu,
            sevk_yeri_fabrika: sevkYeriFabrika,
            fabrika_kodu: fabrikaKodu,
            sevk_yeri_fis_no: sevkYeriFisNo,
            plaka_no: plakaNo,
            notes: notes,
            kalemler: kalemler,
        };

        // Onaylanmis fis duzenlenirken stok hareketi degisiyorsa acik uyari goster
        if (isEdit && initialStockSummary.approvedCount > 0) {
            const newSig = buildStockSignatureFromItems(kalemler, cariKodu);
            if (newSig !== initialStockSignature && typeof window.globalConfirm === "function") {
                window.globalConfirm(
                    t("js.edit_stock_reset_title"),
                    t("js.edit_stock_reset_msg"),
                    function () {
                        sendFisPayload(payload);
                    }
                );
                return;
            }
        }

        sendFisPayload(payload);
    };

    document.addEventListener("DOMContentLoaded", function () {
        if (mevcutDetaylar.length > 0) {
            mevcutDetaylar.forEach((d) => window.kalemEkle(d));
        } else {
            const uyari = document.getElementById("kalemUyari");
            if (uyari) uyari.style.display = "block";
        }
        window.fetchMevcutStok();

        const fisNoEl = document.getElementById("sevk_yeri_fis_no");
        const fabSel = document.getElementById("sevk_yeri_fabrika_select");
        if (fisNoEl) {
            fisNoEl.addEventListener("input", function () {
                clearTimeout(dupTimer);
                dupTimer = setTimeout(checkDuplicateFisNo, 350);
            });
            fisNoEl.addEventListener("blur", checkDuplicateFisNo);
        }
        if (fabSel) {
            fabSel.addEventListener("change", checkDuplicateFisNo);
        }
        updateLiveTotals();
    });
})();
