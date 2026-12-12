/**
 * WoodERP – Ortak Fiş Oluşturma & Düzenleme Form Modülü
 */
(function () {
    const configEl = document.getElementById("fis-form-config");
    if (!configEl) return;

    const config = JSON.parse(configEl.textContent);
    const agacCinsleri = config.agacCinsleri || [];
    const capler = config.capler || [];
    const birimler = config.birimler || [];
    const submitUrl = config.submitUrl;
    const isEdit = Boolean(config.isEdit);
    const mevcutDetaylar = config.mevcutDetaylar || [];
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";

    let kalemSayaci = 0;
    let mevcutStokData = [];

    function escapeHtml(val) {
        return String(val ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function optionlarOlustur(dizi, secilen) {
        const list = [...dizi];
        if (secilen && !list.includes(secilen)) {
            list.unshift(secilen);
        }
        return list
            .map((item) => {
                const esc = escapeHtml(item);
                const selectedAttr = item === secilen ? "selected" : "";
                return `<option value="${esc}" ${selectedAttr}>${esc}</option>`;
            })
            .join("");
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
            const ozet = eslesenler.map((s) => `${s.miktar} ${s.birim}`).join(", ");
            bilgiElementi.className = "text-success fw-bold mt-1 d-block kalem-stok-bilgi";
            bilgiElementi.textContent = `Mevcut Stok: ${ozet}`;
        } else {
            bilgiElementi.className = "text-muted mt-1 d-block kalem-stok-bilgi";
            bilgiElementi.textContent = "Mevcut Stok: 0";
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
        const dFiyat = varsayilan ? varsayilan.birim_fiyat : "";
        const dStokDisi = varsayilan ? Boolean(varsayilan.stok_disi) : false;

        const div = document.createElement("div");
        div.className = "kalem-satiri";
        div.id = `kalem-${idNo}`;
        div.innerHTML = `
            <span class="kalem-no">Sevk Edilen Odun Cinsi ${idNo}</span>
            <button type="button" class="btn-sil-kalem" onclick="kalemSil(${idNo})" aria-label="Satır ${idNo} sil">
                <i class="bi bi-x-lg" aria-hidden="true"></i> Sil
            </button>
            <div class="row g-2 mt-1">
                <div class="col-12 col-sm-6 col-md-3">
                    <label class="form-label" for="kalem-agac-${idNo}">Ağaç Cinsi</label>
                    <select id="kalem-agac-${idNo}" class="form-select kalem-agac" onchange="stokBilgisiGuncelle(this)">${optionlarOlustur(agacCinsleri, dAgac)}</select>
                    <small class="text-muted mt-1 d-block kalem-stok-bilgi" aria-live="polite"></small>
                </div>
                <div class="col-6 col-md-2">
                    <label class="form-label" for="kalem-cap-${idNo}">Çap</label>
                    <select id="kalem-cap-${idNo}" class="form-select kalem-cap">${optionlarOlustur(capler, dCap)}</select>
                </div>
                <div class="col-6 col-md-2">
                    <label class="form-label" for="kalem-miktar-${idNo}">Miktar</label>
                    <input id="kalem-miktar-${idNo}" type="number" class="form-control kalem-miktar" step="0.01" min="0.01" placeholder="0.00" value="${escapeHtml(dMiktar)}">
                </div>
                <div class="col-6 col-md-2">
                    <label class="form-label" for="kalem-birim-${idNo}">Birim</label>
                    <select id="kalem-birim-${idNo}" class="form-select kalem-birim">${optionlarOlustur(birimler, dBirim)}</select>
                </div>
                <div class="col-6 col-md-3">
                    <label class="form-label" for="kalem-fiyat-${idNo}">Birim Fiyat (₺)</label>
                    <input id="kalem-fiyat-${idNo}" type="number" class="form-control kalem-birim-fiyat" step="0.01" min="0" placeholder="0.00" value="${escapeHtml(dFiyat)}">
                </div>
                <div class="col-12 mt-1">
                    <div class="form-check form-switch">
                        <input class="form-check-input kalem-stok-disi" type="checkbox" id="stokDisi-${idNo}" ${dStokDisi ? "checked" : ""}>
                        <label class="form-check-label text-muted small" for="stokDisi-${idNo}">
                            Stok dışı bırak (Mevcut stoktan düşülmez)
                        </label>
                    </div>
                </div>
            </div>
        `;
        container.appendChild(div);
        const agacSelect = div.querySelector(".kalem-agac");
        if (agacSelect) window.stokBilgisiGuncelle(agacSelect);
    };

    window.kalemSil = function (no) {
        const el = document.getElementById(`kalem-${no}`);
        if (el) el.remove();
        if (document.querySelectorAll(".kalem-satiri").length === 0) {
            const uyari = document.getElementById("kalemUyari");
            if (uyari) uyari.style.display = "block";
        }
    };

    function modalGoster(basarili, mesaj) {
        const header = document.getElementById("sonucModalHeader");
        const title = document.getElementById("sonucModalTitle");
        const icon = document.getElementById("sonucModalIcon");
        const body = document.getElementById("sonucModalMesaj");
        const footer = document.getElementById("sonucModalFooter");

        if (basarili) {
            header.className = "modal-header bg-success text-white";
            title.textContent = "İşlem Başarılı";
            icon.innerHTML = '<i class="bi bi-check-circle-fill text-success" aria-hidden="true"></i>';
            if (footer) footer.style.display = "flex";
        } else {
            header.className = "modal-header bg-danger text-white";
            title.textContent = "Hata";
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
        if (plaka) plaka.value = "";
        if (fisNo) fisNo.value = "";
        document.getElementById("kalemlerContainer").innerHTML = "";
        const uyari = document.getElementById("kalemUyari");
        if (uyari) uyari.style.display = "block";
        kalemSayaci = 0;
        mevcutStokData = [];
    };

    window.fisKaydet = async function () {
        const tarih = document.getElementById("tarih").value;
        const cariSelect = document.getElementById("sevk_eden_cari_select");
        const cariManual = document.getElementById("sevk_eden_cari_manual");
        const fabrikaSelect = document.getElementById("sevk_yeri_fabrika_select");
        const fabrikaManual = document.getElementById("sevk_yeri_fabrika_manual");
        const plakaNo = document.getElementById("plaka_no").value.trim();
        const sevkYeriFisNo = document.getElementById("sevk_yeri_fis_no").value.trim();

        let sevkEdenCari = "";
        let cariKodu = null;
        if (cariSelect.value === "other") {
            sevkEdenCari = cariManual.value.trim();
        } else if (cariSelect.value) {
            cariKodu = cariSelect.value;
            sevkEdenCari = cariSelect.options[cariSelect.selectedIndex].dataset.adi || cariSelect.options[cariSelect.selectedIndex].text;
        }

        let sevkYeriFabrika = "";
        let fabrikaKodu = null;
        if (fabrikaSelect.value === "other") {
            sevkYeriFabrika = fabrikaManual.value.trim();
        } else if (fabrikaSelect.value) {
            fabrikaKodu = fabrikaSelect.value;
            sevkYeriFabrika = fabrikaSelect.options[fabrikaSelect.selectedIndex].dataset.adi || fabrikaSelect.options[fabrikaSelect.selectedIndex].text;
        }

        if (!tarih || !sevkEdenCari || !plakaNo || !sevkYeriFabrika || !sevkYeriFisNo) {
            modalGoster(false, "Lütfen tüm kamyon ve fiş bilgilerini eksiksiz doldurun.");
            return;
        }

        const satirlar = document.querySelectorAll(".kalem-satiri");
        if (satirlar.length === 0) {
            modalGoster(false, "Lütfen en az bir odun cinsi satırı ekleyin.");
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
                modalGoster(false, "Lütfen tüm satırlarda geçerli miktar (> 0) ve birim fiyat (>= 0) girin.");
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

        const btn = document.getElementById("btnKaydet");
        const originalHtml = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Kaydediliyor...';

        try {
            const res = await fetch(submitUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken,
                },
                body: JSON.stringify({
                    tarih: tarih,
                    sevk_eden_cari: sevkEdenCari,
                    cari_kodu: cariKodu,
                    sevk_yeri_fabrika: sevkYeriFabrika,
                    fabrika_kodu: fabrikaKodu,
                    sevk_yeri_fis_no: sevkYeriFisNo,
                    plaka_no: plakaNo,
                    kalemler: kalemler,
                }),
            });

            const contentType = res.headers.get("content-type") || "";
            const data = contentType.includes("application/json") ? await res.json() : null;

            if (!res.ok || !data) {
                modalGoster(false, data?.mesaj || `Sunucu hatası (HTTP ${res.status}).`);
                return;
            }

            if (data.durum === "basarili") {
                modalGoster(true, data.mesaj);
            } else {
                modalGoster(false, data.mesaj || "İşlem başarısız.");
            }
        } catch (err) {
            modalGoster(false, "Sunucuya bağlanırken bir hata oluştu.");
        } finally {
            btn.disabled = false;
            btn.innerHTML = originalHtml;
        }
    };

    document.addEventListener("DOMContentLoaded", function () {
        if (isEdit) {
            if (mevcutDetaylar.length > 0) {
                mevcutDetaylar.forEach((d) => window.kalemEkle(d));
            } else {
                const uyari = document.getElementById("kalemUyari");
                if (uyari) uyari.style.display = "block";
            }
        }
        window.fetchMevcutStok();
    });
})();
