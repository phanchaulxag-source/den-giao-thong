"""Đèn giao thông thị trường: lấy số liệu, chấm 8 chỉ số, dựng trang HTML.

Chạy: python cong-cu/den_giao_thong.py
Chỉ dùng thư viện chuẩn. Ngưỡng chấm điểm là giả định ban đầu, chưa kiểm chứng.
"""
import csv
import datetime as dt
import html
import json
import pathlib
import statistics
import time
import urllib.request

GOC = pathlib.Path(__file__).resolve().parent.parent / "chung-khoan" / "den-giao-thong"
GIO_VN = dt.timezone(dt.timedelta(hours=7))
XANH, VANG, DO = "Xanh", "Vàng", "Đỏ"
DIEM = {XANH: 0, VANG: 1, DO: 2}
HANH_DONG = {
    XANH: "Giải ngân đều theo kế hoạch. Có thể tăng tỷ trọng cổ phiếu, nhưng không vượt mức tối đa bạn đã đặt.",
    VANG: "Dừng tăng tỷ trọng, giữ cổ phiếu chất lượng, không dùng margin, giữ thêm tiền mặt.",
    DO: "Bán bớt phần vượt tỷ trọng hoặc cổ phiếu yếu, ưu tiên tiền mặt, không bắt đáy bằng vốn vay.",
}
TEN = {
    "on": "Lãi suất liên ngân hàng qua đêm",
    "ty_gia": "Tỷ giá USD/VND",
    "lai_suat": "Lãi suất tiền gửi và cho vay",
    "tin_dung": "Tăng trưởng tín dụng",
    "cpi": "Lạm phát (CPI)",
    "fed": "Lãi suất Fed và chỉ số USD (DXY)",
    "dong_tien": "Khối ngoại và thanh khoản",
    "dinh_gia": "Định giá VN-Index (P/E, P/B)",
}
BAO_SOM = ("on", "ty_gia", "dong_tien")


# ---------- Quy tắc chấm ----------
def cham_on(lai_suat):
    return DO if lai_suat >= 6 else VANG if lai_suat >= 4 else XANH


def cham_ty_gia(doi_1t, doi_3t):
    """Phần trăm tăng giá USD sau 1 tháng và 3 tháng."""
    if doi_3t > 3 or doi_1t > 2:
        return DO
    return VANG if doi_3t > 1 else XANH


def cham_lai_suat(huong):
    return {"giam": XANH, "ngang": XANH, "nhich": VANG, "tang": DO}[huong]


def cham_tin_dung(tang, muc_tieu, noi_room):
    ty_le = tang / muc_tieu  # tiến độ so với mục tiêu cả năm
    thang_ky_vong = 0.75
    if noi_room and ty_le >= thang_ky_vong:
        return XANH
    return VANG if ty_le >= 0.6 else DO


def cham_cpi(nay, truoc, muc_tieu):
    if nay > muc_tieu and nay > truoc:
        return DO
    if nay > muc_tieu or nay - truoc > 0.3:
        return VANG
    return XANH


def cham_fed(fed_tang_90n, fed_tran, dxy_doi_3t):
    if fed_tang_90n or dxy_doi_3t > 4:
        return DO
    return VANG if fed_tran >= 3.5 or dxy_doi_3t > 1.5 else XANH


def cham_dong_tien(rong_20, moc_ban_manh, ty_le_kl, gia_doi_20):
    """rong_20: mua ròng 20 phiên; ty_le_kl: khối lượng 20 phiên / 60 phiên."""
    if (rong_20 < 0 and rong_20 <= moc_ban_manh) or (gia_doi_20 > 0 and ty_le_kl < 0.85):
        return DO
    return VANG if rong_20 < 0 or ty_le_kl < 0.9 else XANH


def cham_dinh_gia(pe, pe_tb, lai_suat_dang_tang):
    if pe > pe_tb * 1.15 and lai_suat_dang_tang:
        return DO
    return XANH if pe < pe_tb * 0.9 else VANG


def den_tong(diem):
    return DO if diem >= 10 else VANG if diem >= 5 else XANH


def den_xac_nhan(moi, ky_truoc, xac_nhan_truoc):
    """Chỉ đổi đèn khi hai kỳ liên tiếp giống nhau (như sheet Nhật ký)."""
    if moi == ky_truoc:
        return moi
    return xac_nhan_truoc or moi


# ---------- Lấy số liệu ----------
def tai(url, lan=3):
    """Tải JSON; lỗi mạng thì thử lại tối đa `lan` lần, cách nhau 5 giây."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for i in range(lan):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8"))
        except OSError:
            if i == lan - 1:
                raise
            time.sleep(5)


def phien_da_dong(ngay, bay_gio):
    return ngay < bay_gio.date() or bay_gio.hour >= 15


def doi_phan_tram(chuoi, ngay_lui):
    """chuoi: [(ngày, giá)] tăng dần."""
    cuoi_ngay, cuoi = chuoi[-1]
    moc = cuoi_ngay - dt.timedelta(days=ngay_lui)
    cu = [v for d, v in chuoi if d <= moc]
    if not cu:
        raise ValueError("chuỗi không đủ dài")
    return (cuoi / cu[-1] - 1) * 100


def lay_ty_gia(bay_gio):
    try:
        chuoi = []
        for lui in [98, 91, 84, 70, 56, 42, 35, 28, 21, 14, 7, 0]:
            ngay = bay_gio.date() - dt.timedelta(days=lui)
            d = tai(f"https://www.vietcombank.com.vn/api/exchangerates?date={ngay}")
            ban = next(float(x["sell"]) for x in d["Data"] if x["currencyCode"] == "USD")
            chuoi.append((ngay, ban))
        ten, nguon, url = "Giá bán USD", "Vietcombank", "https://www.vietcombank.com.vn/vi-VN/KHCN/Cong-cu-Tien-ich/Ty-gia"
    except Exception as loi:
        print(f"Vietcombank lỗi ({loi}), dùng Yahoo Finance thay thế")
        r = tai("https://query1.finance.yahoo.com/v8/finance/chart/VND=X?range=6mo&interval=1d")["chart"]["result"][0]
        chuoi = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), c)
                 for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c]
        ten, nguon, url = "Tỷ giá USD thị trường", "Yahoo Finance (dự phòng vì Vietcombank lỗi)", "https://finance.yahoo.com/quote/VND=X"
    m1, m3 = doi_phan_tram(chuoi, 28), doi_phan_tram(chuoi, 91)
    return dict(mau=cham_ty_gia(m1, m3), so=f"{chuoi[-1][1]:,.0f}".replace(",", "."),
                ly_do=f"{ten} đổi {m1:+.1f}% trong 1 tháng, {m3:+.1f}% trong 3 tháng",
                ngay=chuoi[-1][0], chuoi=chuoi, nguon=nguon, url=url)


def lay_fed(bay_gio):
    d = tai("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/120.json")["refRates"]
    d.sort(key=lambda x: x["effectiveDate"])
    moc = str(bay_gio.date() - dt.timedelta(days=90))
    gan = [x for x in d if x["effectiveDate"] >= moc]
    truoc = [x for x in d if x["effectiveDate"] < moc]
    nen = (truoc[-1] if truoc else gan[0])["targetRateTo"]
    tang = any(x["targetRateTo"] > nen for x in gan)
    y = tai("https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?range=1y&interval=1d")
    r = y["chart"]["result"][0]
    chuoi = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), c)
             for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c]
    m3 = doi_phan_tram(chuoi, 91)
    cuoi = gan[-1]
    return dict(mau=cham_fed(tang, cuoi["targetRateTo"], m3),
                so=f"Fed {cuoi['targetRateFrom']:.2f}–{cuoi['targetRateTo']:.2f}% · DXY {chuoi[-1][1]:.1f}",
                ly_do=f"Fed {'có' if tang else 'không'} tăng lãi trong 90 ngày; DXY đổi {m3:+.1f}% trong 3 tháng",
                ngay=chuoi[-1][0], chuoi=chuoi, nguon="Fed New York, Yahoo Finance",
                url="https://www.newyorkfed.org/markets/reference-rates/effr")


def lay_dong_tien(bay_gio):
    den = int(bay_gio.timestamp())
    g = tai("https://dchart-api.vndirect.com.vn/dchart/history?symbol=VNINDEX&resolution=D"
            f"&from={den - 200 * 86400}&to={den}")
    phien = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), c, v)
             for t, c, v in zip(g["t"], g["c"], g["v"])]
    phien = [p for p in phien if phien_da_dong(p[0], bay_gio)]
    f = tai("https://api-finfo.vndirect.com.vn/v4/foreigns?q=code:VNINDEX&sort=tradingDate:desc&size=600")
    rong = sorted((dt.date.fromisoformat(x["tradingDate"]), x["netVal"]) for x in f["data"])
    rong = [p for p in rong if phien_da_dong(p[0], bay_gio)]
    tong = [sum(v for _, v in rong[i - 20:i]) for i in range(20, len(rong) + 1)]
    moc = statistics.quantiles(tong, n=5)[0]
    kl = [p[2] for p in phien]
    ty_le = statistics.mean(kl[-20:]) / statistics.mean(kl[-60:])
    gia = (phien[-1][1] / phien[-21][1] - 1) * 100
    return dict(mau=cham_dong_tien(tong[-1], moc, ty_le, gia),
                so=f"VN-Index {phien[-1][1]:,.0f} điểm".replace(",", "."),
                ly_do=(f"20 phiên: khối ngoại {'mua' if tong[-1] >= 0 else 'bán'} ròng "
                       f"{abs(tong[-1]) / 1e9:,.0f} tỷ; chỉ số {gia:+.1f}%; thanh khoản bằng "
                       f"{ty_le * 100:.0f}% mức trung bình 60 phiên"),
                ngay=phien[-1][0], chuoi=[(p[0], p[1]) for p in phien],
                nguon="VNDirect (kênh dữ liệu không chính thức)", url="https://dstock.vndirect.com.vn/")


NHOM_VIN = ("VIC", "VHM", "VRE", "VPL")


def bo_nhom(von_hoa, pe, pb, nhom):
    """P/E, P/B của cả thị trường sau khi bỏ một nhóm mã.

    nhom: [(vốn hóa, P/E, P/B)]. Lợi nhuận = vốn hóa / P/E, vốn chủ = vốn hóa / P/B.
    Trả về (P/E, P/B, tỷ trọng vốn hóa của nhóm, %).
    """
    mv = sum(m for m, _, _ in nhom)
    ln = von_hoa / pe - sum(m / p for m, p, _ in nhom)
    vcs = von_hoa / pb - sum(m / b for m, _, b in nhom)
    return (von_hoa - mv) / ln, (von_hoa - mv) / vcs, mv / von_hoa * 100


def lay_dinh_gia(lai_suat_tang):
    def chuoi(ma, code="VNINDEX"):
        d = tai("https://api-finfo.vndirect.com.vn/v4/ratios?q=ratioCode:"
                f"{ma}~code:{code}&sort=reportDate:desc&size=3000")["data"]
        return sorted((dt.date.fromisoformat(x["reportDate"]), x["value"]) for x in d)

    pe, pb = chuoi("PRICE_TO_EARNINGS"), chuoi("PRICE_TO_BOOK")
    tb = statistics.mean(v for _, v in pe)
    tb_pb = statistics.mean(v for _, v in pb)
    ket_qua = dict(mau=cham_dinh_gia(pe[-1][1], tb, lai_suat_tang),
                   so=f"P/E {pe[-1][1]:.1f} · P/B {pb[-1][1]:.2f}",
                   ly_do=f"Trung bình từ {pe[0][0].year}: P/E {tb:.1f}, P/B {tb_pb:.2f} (đèn chấm theo P/E)",
                   ngay=pe[-1][0], chuoi=pe, nguon="VNDirect (kênh dữ liệu không chính thức)",
                   url="https://dstock.vndirect.com.vn/")
    try:
        bang = {"VNINDEX": [dict(chuoi(r)) for r in ("MARKETCAP", "PRICE_TO_EARNINGS", "PRICE_TO_BOOK")]}
        for ma in NHOM_VIN:
            bang[ma] = [dict(chuoi(r, ma)) for r in ("MARKETCAP", "PRICE_TO_EARNINGS", "PRICE_TO_BOOK")]
        ngay_co = sorted(set(bang["VNINDEX"][0]) & set(bang["VNINDEX"][1]) & set(bang["VNINDEX"][2]))
        lich_su = []
        for n in ngay_co:
            # mã chưa niêm yết ở ngày đó (như VPL trước 5/2025) thì không có trong nhóm
            nhom = [tuple(c[n] for c in bang[ma]) for ma in NHOM_VIN if all(n in c for c in bang[ma])]
            lich_su.append((n, *bo_nhom(*(c[n] for c in bang["VNINDEX"]), nhom)))
        n, pe_bo, pb_bo, ty = lich_su[-1]
        tb_bo = statistics.mean(x[1] for x in lich_su)
        ket_qua["phu"] = (f"Bỏ nhóm Vin ({', '.join(NHOM_VIN)}, chiếm {ty:.0f}% vốn hóa): P/E {pe_bo:.1f} · "
                          f"P/B {pb_bo:.2f}. Trung bình từ {lich_su[0][0].year}: P/E {tb_bo:.1f}")
    except Exception as loi:
        print(f"Không tính được P/E bỏ nhóm Vin: {loi}")
        ket_qua["phu"] = "Bỏ nhóm Vin: chưa tính được, chạy lại sau"
    return ket_qua


def tu_tay(tay):
    on, ls, td, cpi = tay["on"], tay["lai_suat"], tay["tin_dung"], tay["cpi"]

    def muc(m, mau, so, ly_do, han):
        return dict(mau=mau, so=so, ly_do=ly_do, ngay=dt.date.fromisoformat(m["ngay"]),
                    chuoi=[], nguon=m["nguon"], url=m["url"], han=han, tay=True)

    return {
        "on": muc(on, cham_on(on["lai_suat"]), f"{on['lai_suat']}%/năm",
                  "Dưới 4% xanh, 4 đến dưới 6% vàng, từ 6% đỏ", 5),
        "lai_suat": muc(ls, cham_lai_suat(ls["huong"]), "Giảm nhẹ" if ls["huong"] == "giam" else ls["huong"],
                        ls["mo_ta"], 45),
        "tin_dung": muc(td, cham_tin_dung(td["tang_tu_dau_nam"], td["muc_tieu"], td["noi_room"]),
                        f"+{td['tang_tu_dau_nam']}% từ đầu năm",
                        f"Mục tiêu cả năm {td['muc_tieu']:.0f}%; " + ("room đã được nới" if td["noi_room"] else "room chưa nới"), 45),
        "cpi": muc(cpi, cham_cpi(cpi["cung_ky"], cpi["cung_ky_thang_truoc"], cpi["muc_tieu"]),
                   f"{cpi['cung_ky']}% so cùng kỳ",
                   f"Tháng trước {cpi['cung_ky_thang_truoc']}%; mục tiêu khoảng {cpi['muc_tieu']}%", 45),
    }


def thu_thap(tay, bay_gio):
    ket_qua = tu_tay(tay)
    for ma, ham in [("ty_gia", lambda: lay_ty_gia(bay_gio)), ("fed", lambda: lay_fed(bay_gio)),
                    ("dong_tien", lambda: lay_dong_tien(bay_gio)),
                    ("dinh_gia", lambda: lay_dinh_gia(tay["lai_suat"]["huong"] in ("tang", "nhich")))]:
        try:
            ket_qua[ma] = ham()
            ket_qua[ma]["han"] = 5
        except Exception as loi:  # một nguồn hỏng không được làm hỏng cả trang
            print(f"Không lấy được {TEN[ma]}: {loi}")
            ket_qua[ma] = dict(mau=None, so="Chưa lấy được", ly_do="Nguồn không phản hồi, chạy lại sau",
                               ngay=None, chuoi=[], nguon="", url="", han=0)
    return {ma: ket_qua[ma] for ma in TEN}


# ---------- Chỉ số bổ sung (không cộng vào 16 điểm) ----------
def theo_nguong(gia_tri, vang, do):
    """Giá trị càng lớn càng xấu."""
    return DO if gia_tri >= do else VANG if gia_tri >= vang else XANH


def rsi(gia, n=14):
    doi = [b - a for a, b in zip(gia, gia[1:])]
    tang = sum(max(x, 0) for x in doi[:n]) / n
    giam = sum(max(-x, 0) for x in doi[:n]) / n
    for x in doi[n:]:
        tang = (tang * (n - 1) + max(x, 0)) / n
        giam = (giam * (n - 1) + max(-x, 0)) / n
    return 100.0 if giam == 0 else 100 - 100 / (1 + tang / giam)


def sut_tu_dinh(gia):
    return (gia[-1] / max(gia[-250:]) - 1) * 100


def lay_vndirect(ma, bay_gio):
    den = int(bay_gio.timestamp())
    g = tai("https://dchart-api.vndirect.com.vn/dchart/history?symbol=" + ma +
            f"&resolution=D&from={den - 500 * 86400}&to={den}")
    c = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), v) for t, v in zip(g["t"], g["c"])]
    return [x for x in c if phien_da_dong(x[0], bay_gio)]


def lay_yahoo(ma):
    r = tai(f"https://query1.finance.yahoo.com/v8/finance/chart/{ma}?range=2y&interval=1d")["chart"]["result"][0]
    lech = r["meta"].get("gmtoffset", 0)
    return [(dt.datetime.fromtimestamp(t + lech, dt.timezone.utc).date(), c)
            for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c]


def the_so(x, le=0):
    return f"{x:,.{le}f}".translate(str.maketrans(",.", ".,"))


def ky_thuat_xu_huong(c):
    g = [v for _, v in c]
    ma50, ma200 = statistics.mean(g[-50:]), statistics.mean(g[-200:])
    duoi = (g[-1] < ma50) + (g[-1] < ma200)
    return (XANH, VANG, DO)[duoi], the_so(g[-1]), (
        f"Trung bình 50 phiên {the_so(ma50)}, 200 phiên {the_so(ma200)}. Dưới một đường vàng, dưới cả hai đỏ")


def ky_thuat_sut_giam(c):
    s = sut_tu_dinh([v for _, v in c])
    return theo_nguong(-s, 10, 20), f"{s:.1f}%", "So với đỉnh 250 phiên. Giảm từ 10% vàng, từ 20% đỏ"


def ky_thuat_bien_dong(c):
    g = [v for _, v in c][-21:]
    bd = statistics.stdev(b / a - 1 for a, b in zip(g, g[1:])) * 250 ** 0.5 * 100
    return theo_nguong(bd, 20, 30), f"{bd:.0f}%/năm", "Độ dao động 20 phiên. Từ 20% vàng, từ 30% đỏ"


def ky_thuat_rsi(c):
    r = rsi([v for _, v in c])
    return (VANG if r >= 70 or r <= 30 else XANH), f"{r:.0f}", "Trên 70 là mua quá đà, dưới 30 là bán quá đà"


def tg_vix(c):
    v = c[-1][1]
    return theo_nguong(v, 20, 30), f"{v:.1f}", "Chỉ số sợ hãi. Từ 20 vàng, từ 30 đỏ"


def tg_lai_my(c):
    moc = c[-1][0] - dt.timedelta(days=91)
    doi = c[-1][1] - [v for d, v in c if d <= moc][-1]
    return theo_nguong(doi, 0.2, 0.5), f"{c[-1][1]:.2f}%", (
        f"Đổi {doi:+.2f} điểm % trong 3 tháng. Tăng từ 0,2 vàng, từ 0,5 đỏ")


def tg_dau(c):
    m3 = doi_phan_tram(c, 91)
    return theo_nguong(m3, 10, 20), f"{c[-1][1]:.1f} USD", f"Đổi {m3:+.1f}% trong 3 tháng. Tăng từ 10% vàng, từ 20% đỏ"


def tg_thuong_hai(c):
    m3 = doi_phan_tram(c, 91)
    return theo_nguong(-m3, 5, 10), the_so(c[-1][1]), f"Đổi {m3:+.1f}% trong 3 tháng. Giảm từ 5% vàng, từ 10% đỏ"


def tg_vang(c):
    m3 = doi_phan_tram(c, 91)
    return None, f"{the_so(c[-1][1])} USD/ounce", f"Đổi {m3:+.1f}% trong 3 tháng. Chỉ để theo dõi"


def lay_co_so(bay_gio):
    a, b = lay_vndirect("VN30F1M", bay_gio), lay_vndirect("VN30", bay_gio)
    nen = dict(b)
    c = [(d, (v / nen[d] - 1) * 100) for d, v in a if d in nen]
    x = c[-1][1]
    mau = DO if x <= -1 else VANG if x <= -0.3 else XANH
    return c, (mau, f"{x:+.2f}%", "Phái sinh so với VN30. Thấp hơn 0,3% vàng, thấp hơn 1% đỏ (nhà đầu tư bi quan)")


def bo_sung(tay, bay_gio):
    vnd = ("VNDirect (không chính thức)", "https://dstock.vndirect.com.vn/")
    yh = lambda ma: ("Yahoo Finance", f"https://finance.yahoo.com/quote/{ma}")
    nhom = {"Kỹ thuật thị trường Việt Nam": [], "Thế giới": [], "Kinh tế và thị trường Việt Nam": []}

    def them(ten_nhom, ten, nguon, lay):
        try:
            c, (mau, so, ly_do) = lay()
            k = dict(mau=mau, so=so, ly_do=ly_do, ngay=c[-1][0], chuoi=c[-250:], nguon=nguon[0], url=nguon[1], han=5)
        except Exception as loi:
            print(f"Không lấy được {ten}: {loi}")
            k = dict(mau=None, so="Chưa lấy được", ly_do="Nguồn không phản hồi", ngay=None,
                     chuoi=[], nguon="", url="", han=0)
        nhom[ten_nhom].append((ten, k))

    for ten, ham in [("Xu hướng VN-Index", ky_thuat_xu_huong), ("Mức giảm từ đỉnh", ky_thuat_sut_giam),
                     ("Độ biến động", ky_thuat_bien_dong), ("Sức mạnh giá (RSI 14)", ky_thuat_rsi)]:
        them("Kỹ thuật thị trường Việt Nam", ten, vnd,
             lambda h=ham: (lambda c: (c, h(c)))(lay_vndirect("VNINDEX", bay_gio)))
    them("Kỹ thuật thị trường Việt Nam", "Chênh lệch phái sinh VN30", vnd, lambda: lay_co_so(bay_gio))
    for ten, ma, ham in [("Chỉ số S&P 500 (Mỹ), mức giảm từ đỉnh", "%5EGSPC", ky_thuat_sut_giam),
                         ("VIX", "%5EVIX", tg_vix), ("Lợi suất trái phiếu Mỹ 10 năm", "%5ETNX", tg_lai_my),
                         ("Giá dầu Brent", "BZ=F", tg_dau), ("Chứng khoán Trung Quốc (Thượng Hải)", "000001.SS", tg_thuong_hai),
                         ("Giá vàng thế giới", "GC=F", tg_vang)]:
        them("Thế giới", ten, yh(ma), lambda m=ma, h=ham: (lambda c: (c, h(c)))(lay_yahoo(m)))
    for m in tay.get("bo_sung", []):
        k = dict(m, ngay=dt.date.fromisoformat(m["ngay"]), chuoi=[], tay=True)
        nhom["Kinh tế và thị trường Việt Nam"].append((m["ten"], k))
    return nhom


# ---------- Nhật ký ----------
COT = ["tuan", "ngay"] + list(TEN) + ["diem", "den", "den_xac_nhan"]


def ghi_nhat_ky(duong_dan, ket_qua, diem, bay_gio):
    """Mỗi tuần một dòng; chạy lại trong tuần thì cập nhật dòng đó."""
    dong = []
    if duong_dan.exists():
        with duong_dan.open(encoding="utf-8-sig", newline="") as f:
            dong = list(csv.DictReader(f))
    y, w, _ = bay_gio.isocalendar()
    tuan = f"{y}-T{w:02d}"
    dong = [d for d in dong if d["tuan"] != tuan]
    truoc = dong[-1] if dong else {}
    moi = den_tong(diem)
    xn = den_xac_nhan(moi, truoc.get("den"), truoc.get("den_xac_nhan"))
    dong.append({"tuan": tuan, "ngay": str(bay_gio.date()), **{m: k["mau"] for m, k in ket_qua.items()},
                 "diem": diem, "den": moi, "den_xac_nhan": xn})
    with duong_dan.open("w", encoding="utf-8-sig", newline="") as f:
        g = csv.DictWriter(f, COT)
        g.writeheader()
        g.writerows(dong)
    return xn, dong


def bao_doi_den(den, diem):
    """Ghi thong-bao.md khi đèn xác nhận đổi màu; máy chủ dùng file này để gửi email."""
    nho, bao = GOC / "trang-thai.json", GOC / "thong-bao.md"
    bao.unlink(missing_ok=True)
    cu = json.loads(nho.read_text(encoding="utf-8"))["den"] if nho.exists() else None
    if cu and cu != den:
        bao.write_text(f"Đèn chuyển từ {cu} sang {den} ({diem}/16 điểm).\n\n{HANH_DONG[den]}\n", encoding="utf-8")
    nho.write_text(json.dumps({"den": den}, ensure_ascii=False), encoding="utf-8")


# ---------- Dựng trang ----------
KIEU = """
:root{color-scheme:light;--nen:#f3f4f6;--the:#ffffff;--vien:#e3e6eb;--chu:#14171c;--mo:#566070;--nhan:#1d64d8;
--xanh:#16884a;--vang:#9a6400;--do:#c8382f;--hop-den:#e6e8ec;--bong-tat:.16}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--nen:#0f1115;--the:#171a21;--vien:#262b36;--chu:#e8eaed;
--mo:#9aa3b2;--nhan:#5b9cff;--xanh:#34c77b;--vang:#f2b84b;--do:#f2645a;--hop-den:#0b0d10;--bong-tat:.18}}
*{box-sizing:border-box}body{margin:0;background:var(--nen);color:var(--chu);font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1000px;margin:auto;padding:20px 16px 40px}h1{font-size:22px;font-weight:600;margin:4px 0}
h2{font-size:13px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--mo);margin:28px 0 10px}
a{color:var(--nhan)}.mo{color:var(--mo);font-size:14px}
.the{background:var(--the);border:1px solid var(--vien);border-radius:14px;padding:16px}
.luoi{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr))}
.hero{display:grid;grid-template-columns:72px minmax(0,1fr);gap:18px;margin-top:14px}
.cot-den{background:var(--hop-den);border-radius:36px;padding:10px 0;display:flex;flex-direction:column;align-items:center;gap:9px;align-self:start}
.bong{width:44px;height:44px;border-radius:50%;opacity:var(--bong-tat)}.bong.bat{opacity:1}
.bong.do{background:var(--do)}.bong.vang{background:var(--vang)}.bong.xanh{background:var(--xanh)}
.den-ten{font-size:30px;font-weight:600;line-height:1.2}.den-ten .mo{font-size:17px;font-weight:400}
.thanh{position:relative;display:flex;gap:3px;height:10px;margin:14px 0 6px}
.thanh span{border-radius:5px}.v-xanh{background:var(--xanh)}.v-vang{background:var(--vang)}.v-do{background:var(--do)}
.kim{position:absolute;top:-5px;width:4px;height:20px;margin-left:-2px;border-radius:2px;background:var(--chu);box-shadow:0 0 0 2px var(--the)}
.hanh-dong{font-size:17px;margin-top:12px}.tom{margin:12px 0 6px;padding-top:12px;border-top:1px solid var(--vien)}
.chip{display:inline-block;font-size:12.5px;font-weight:600;padding:2px 10px;border-radius:999px;line-height:1.5;
color:var(--mo);background:color-mix(in srgb,var(--mo) 14%,transparent)}
.chip.Xanh{color:var(--xanh);background:color-mix(in srgb,var(--xanh) 15%,transparent)}
.chip.Vàng{color:var(--vang);background:color-mix(in srgb,var(--vang) 15%,transparent)}
.chip.Đỏ{color:var(--do);background:color-mix(in srgb,var(--do) 15%,transparent)}
.ten-the{font-size:14px;color:var(--mo);margin-left:6px}
.so{font-size:24px;font-weight:600;margin:8px 0 2px;letter-spacing:-.01em}.phu{font-weight:600;margin:0 0 4px;font-size:14px}
.canh{border:2px solid var(--do);margin-top:12px;font-weight:600;color:var(--do)}
details.the{margin:12px 0}details.the>summary{cursor:pointer;font-weight:600}.hd ol{padding-left:20px;margin:10px 0}.hd li{margin:6px 0}
.tin{border-left:4px solid var(--nhan);border-radius:4px 14px 14px 4px}
.dau-the{display:flex;justify-content:space-between;gap:8px;align-items:flex-start;flex-wrap:wrap}.dau-the>div{flex:1;min-width:0}
.hoi{flex-basis:auto}.hoi[open]{flex-basis:100%}.hoi>summary,.nut{list-style:none;display:inline-grid;place-items:center;
width:28px;height:28px;border-radius:50%;border:1px solid var(--vien);cursor:pointer;font-weight:600;font-size:14px;color:var(--mo)}
.hoi>summary::-webkit-details-marker{display:none}.hoi[open]>summary{float:right;color:var(--nhan);border-color:var(--nhan)}
.hoi p{margin:6px 0;font-size:14px}dt{font-weight:600;margin-top:10px}dd{margin:0;color:var(--mo)}
.bieu{position:relative;margin:10px 0 2px}svg{width:100%;height:52px;display:block}
polyline{fill:none;stroke:var(--nhan);stroke-width:2;vector-effect:non-scaling-stroke;stroke-linejoin:round}
.vach{position:absolute;top:0;bottom:0;width:1px;background:var(--mo);display:none}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:8px 6px;border-bottom:1px solid var(--vien);text-align:left}
th{color:var(--mo);font-weight:600}tr:last-child td{border-bottom:0}
.dem{display:flex;gap:16px;flex-wrap:wrap;align-items:center}
@media (max-width:520px){.hero{grid-template-columns:52px minmax(0,1fr);gap:14px}.bong{width:32px;height:32px}.den-ten{font-size:25px}}
"""
KICH_BAN = """
document.querySelectorAll('.bieu').forEach(function(b){
 var d=JSON.parse(b.dataset.d),n=b.nextElementSibling,g=n.textContent,v=b.querySelector('.vach');
 function di(e){var r=b.getBoundingClientRect(),x=Math.min(1,Math.max(0,(e.clientX-r.left)/r.width));
  var p=d[Math.round(x*(d.length-1))];v.style.display='block';v.style.left=(x*100)+'%';
  n.textContent=p[0]+': '+p[1].toLocaleString('vi-VN')}
 b.addEventListener('pointermove',di);b.addEventListener('pointerdown',di);
 b.addEventListener('pointerleave',function(){v.style.display='none';n.textContent=g})});
"""


def e(x):
    return html.escape(str(x))


def ngay_vn(d):
    return d.strftime("%d/%m/%Y")


def bieu_do(chuoi):
    if len(chuoi) < 2:
        return ""
    buoc = max(1, len(chuoi) // 150)
    c = chuoi[::-1][::buoc][::-1]
    lo, hi = min(v for _, v in c), max(v for _, v in c)
    rong = (hi - lo) or 1
    diem = " ".join(f"{i * 300 / (len(c) - 1):.1f},{52 - (v - lo) / rong * 48:.1f}" for i, (_, v) in enumerate(c))
    du_lieu = e(json.dumps([[ngay_vn(d), round(v, 2)] for d, v in c]))
    return (f'<div class="bieu" data-d="{du_lieu}"><svg viewBox="0 0 300 56" preserveAspectRatio="none" role="img" '
            f'aria-label="Xu hướng"><polyline points="{diem}"/></svg><div class="vach"></div></div>'
            f'<div class="mo">Từ {ngay_vn(c[0][0])} đến {ngay_vn(c[-1][0])}. Chạm vào đường để xem số.</div>')


def cham_mau(mau, chu=None):
    return f'<span class="chip {mau or ""}">{chu or mau or "Chưa có"}</span>'


# ---------- Hướng dẫn cho người mới ----------
# Mỗi chỉ số: (là gì, vì sao ảnh hưởng chứng khoán, màu nghĩa là gì). Màu khớp đúng các hàm cham_* ở trên.
GIAI_THICH = {
    "on": ("Lãi suất các ngân hàng cho nhau vay trong một đêm.",
           "Lãi này tăng nghĩa là tiền trong hệ thống ngân hàng đang thiếu; tiền chảy vào chứng khoán thường ít đi.",
           "Dưới 4% xanh, 4% đến dưới 6% vàng, từ 6% đỏ."),
    "ty_gia": ("Giá một đô la Mỹ tính bằng tiền đồng (giá bán của Vietcombank).",
               "USD tăng nhanh làm nhà đầu tư nước ngoài lỗ khi đổi tiền, dễ bán cổ phiếu; Ngân hàng Nhà nước có thể phải hút tiền về.",
               "Đỏ nếu USD tăng hơn 2% trong 1 tháng hoặc hơn 3% trong 3 tháng; vàng nếu tăng hơn 1% trong 3 tháng; còn lại xanh."),
    "lai_suat": ("Lãi ngân hàng trả cho tiền gửi và lấy khi cho vay.",
                 "Lãi gửi cao thì nhiều người để tiền ở ngân hàng thay vì mua cổ phiếu; lãi vay cao làm doanh nghiệp lãi ít đi.",
                 "Giảm hoặc đi ngang xanh, nhích lên vàng, tăng liên tục đỏ."),
    "tin_dung": ("Tổng tiền ngân hàng cho vay tăng bao nhiêu so với đầu năm.",
                 "Tín dụng tăng đều là tiền đang được bơm vào nền kinh tế; tín dụng bị siết thì doanh nghiệp và nhà đầu tư thiếu vốn.",
                 "Xanh nếu đạt từ 75% mục tiêu năm và được nới hạn mức; vàng nếu từ 60%; thấp hơn là đỏ."),
    "cpi": ("Mức tăng giá hàng hóa, dịch vụ so với cùng kỳ năm trước (lạm phát).",
            "Lạm phát cao buộc Ngân hàng Nhà nước giữ lãi suất cao, không tốt cho cổ phiếu.",
            "Đỏ nếu vượt mục tiêu và còn tăng; vàng nếu vượt mục tiêu hoặc tăng hơn 0,3 điểm % so tháng trước; còn lại xanh."),
    "fed": ("Lãi suất của Ngân hàng Trung ương Mỹ (Fed) và chỉ số sức mạnh đồng USD (DXY).",
            "Fed tăng lãi hoặc USD mạnh lên thì tiền rút khỏi các thị trường mới nổi như Việt Nam, tỷ giá chịu áp lực.",
            "Đỏ nếu Fed tăng lãi trong 90 ngày qua hoặc DXY tăng hơn 4% trong 3 tháng; vàng nếu lãi Fed từ 3,5% hoặc DXY tăng hơn 1,5%; còn lại xanh."),
    "dong_tien": ("Nhà đầu tư nước ngoài mua hay bán ròng, và khối lượng giao dịch so với bình thường.",
                  "Thanh khoản cạn khi giá vẫn tăng là dấu hiệu đà tăng yếu; khối ngoại bán mạnh kéo giá các mã lớn.",
                  "Đỏ nếu 20 phiên bán ròng nằm trong mức mạnh nhất 20% lịch sử, hoặc giá tăng mà khối lượng dưới 85% bình thường; "
                  "vàng nếu bán ròng hoặc khối lượng dưới 90%; còn lại xanh."),
    "dinh_gia": ("P/E: trả bao nhiêu đồng để mua 1 đồng lợi nhuận mỗi năm. P/B: giá so với tài sản ròng của doanh nghiệp.",
                 "Số càng thấp thì cổ phiếu càng rẻ, rủi ro mua đắt càng thấp. Nhóm Vin có P/E rất cao nên làm số chung bị kéo lên.",
                 "Xanh nếu P/E thấp hơn trung bình nhiều năm từ 10% trở lên; đỏ nếu cao hơn 15% và lãi suất đang tăng; còn lại vàng."),
    "Xu hướng VN-Index": ("So giá hiện tại với giá trung bình 50 phiên (khoảng 2,5 tháng) và 200 phiên (khoảng 10 tháng).",
                          "Giá nằm dưới cả hai đường trung bình thường là thị trường đang trong xu hướng giảm.",
                          "Trên cả hai xanh, dưới một đường vàng, dưới cả hai đỏ."),
    "Mức giảm từ đỉnh": ("VN-Index đang thấp hơn mức cao nhất trong 1 năm bao nhiêu phần trăm.",
                         "Cho biết thị trường đã giảm sâu đến đâu.", "Giảm dưới 10% xanh, từ 10% vàng, từ 20% đỏ."),
    "Độ biến động": ("Giá dao động lên xuống mạnh hay yếu trong 20 phiên gần nhất, quy ra mức một năm.",
                     "Dao động mạnh thường đi kèm lúc thị trường hoảng loạn.", "Dưới 20% xanh, từ 20% vàng, từ 30% đỏ."),
    "Sức mạnh giá (RSI 14)": ("Thang 0 đến 100 đo giá tăng hay giảm nhiều hơn trong 14 phiên.",
                              "Trên 70 là mua quá đà, dễ chỉnh; dưới 30 là bán quá đà, dễ hồi.",
                              "Từ 30 đến dưới 70 xanh, ngoài khoảng đó vàng."),
    "Chênh lệch phái sinh VN30": ("Giá hợp đồng tương lai VN30 so với chỉ số VN30 thật.",
                                  "Phái sinh thấp hơn nhiều là nhà đầu tư đang bi quan về giá sắp tới.",
                                  "Thấp hơn từ 0,3% vàng, từ 1% đỏ."),
    "Chỉ số S&P 500 (Mỹ), mức giảm từ đỉnh": ("Chỉ số 500 công ty lớn nhất Mỹ thấp hơn đỉnh 1 năm bao nhiêu.",
                                              "Chứng khoán Mỹ giảm mạnh thường kéo theo các thị trường khác.",
                                              "Giảm dưới 10% xanh, từ 10% vàng, từ 20% đỏ."),
    "VIX": ("Chỉ số \"sợ hãi\" của chứng khoán Mỹ.", "VIX cao là nhà đầu tư toàn cầu đang lo lắng, dễ bán tài sản rủi ro.",
            "Dưới 20 xanh, từ 20 vàng, từ 30 đỏ."),
    "Lợi suất trái phiếu Mỹ 10 năm": ("Lãi chính phủ Mỹ trả khi vay 10 năm.",
                                      "Lợi suất này tăng nhanh thì tiền toàn cầu ưu tiên về Mỹ, cổ phiếu nơi khác kém hấp dẫn.",
                                      "Tăng dưới 0,2 điểm % trong 3 tháng xanh, từ 0,2 vàng, từ 0,5 đỏ."),
    "Giá dầu Brent": ("Giá dầu thô thế giới.", "Dầu tăng mạnh đẩy lạm phát và chi phí doanh nghiệp lên.",
                      "Tăng dưới 10% trong 3 tháng xanh, từ 10% vàng, từ 20% đỏ."),
    "Chứng khoán Trung Quốc (Thượng Hải)": ("Chỉ số chứng khoán Thượng Hải.",
                                            "Trung Quốc là bạn hàng lớn nhất của Việt Nam; thị trường này yếu là dấu hiệu kinh tế khu vực yếu.",
                                            "Giảm dưới 5% trong 3 tháng xanh, từ 5% vàng, từ 10% đỏ."),
    "Giá vàng thế giới": ("Giá vàng tính bằng USD mỗi ounce.",
                          "Vàng tăng mạnh thường là lúc nhà đầu tư tìm nơi trú ẩn. Chỉ để theo dõi, không chấm màu.", "Không chấm màu."),
    "Tăng trưởng GDP": ("Tốc độ tăng của toàn bộ nền kinh tế so với cùng kỳ năm trước.",
                        "Kinh tế tăng nhanh thì doanh nghiệp bán được nhiều hàng, lợi nhuận tăng.", "Tăng tốc xanh."),
    "PMI sản xuất": ("Khảo sát các nhà máy: trên 50 là sản xuất mở rộng, dưới 50 là thu hẹp.",
                     "Báo sớm sức khỏe sản xuất và xuất khẩu.", "Từ 50 xanh, 48 đến dưới 50 vàng, dưới 48 đỏ."),
    "Vốn FDI thực hiện": ("Tiền doanh nghiệp nước ngoài thực sự giải ngân đầu tư vào Việt Nam.",
                          "Cho thấy niềm tin dài hạn của nhà đầu tư nước ngoài và hỗ trợ tỷ giá.", "Tăng xanh, giảm vàng."),
    "Cán cân thương mại": ("Xuất khẩu trừ nhập khẩu. Dương là xuất siêu, âm là nhập siêu.",
                           "Xuất siêu mang ngoại tệ về, giúp tỷ giá ổn định.", "Lũy kế nhập siêu là vàng."),
    "Dư nợ margin toàn thị trường": ("Tổng tiền nhà đầu tư vay công ty chứng khoán để mua cổ phiếu.",
                                     "Margin quá cao thì khi giá giảm dễ bị bán giải chấp dây chuyền, giá rơi nhanh hơn.",
                                     "Cao kỷ lục là vàng."),
    "Nâng hạng thị trường (FTSE)": ("Việt Nam được xếp lên nhóm thị trường mới nổi.",
                                    "Các quỹ theo chỉ số thị trường mới nổi phải mua cổ phiếu Việt Nam. Chỉ để theo dõi.",
                                    "Không chấm màu."),
}

TEN_NGAN = {"on": "lãi suất qua đêm", "ty_gia": "tỷ giá", "lai_suat": "lãi gửi và vay", "tin_dung": "tín dụng",
            "cpi": "lạm phát", "fed": "Fed và đồng USD", "dong_tien": "dòng tiền khối ngoại",
            "dinh_gia": "định giá"}

TU_DIEN = [
    ("P/E", "Giá cổ phiếu chia lợi nhuận mỗi cổ phiếu trong 1 năm. P/E 10 nghĩa là trả 10 đồng cho 1 đồng lợi nhuận."),
    ("P/B", "Giá cổ phiếu chia giá trị sổ sách (tài sản trừ nợ). Dưới 1 là mua rẻ hơn giá trị sổ sách."),
    ("VN-Index", "Chỉ số đo giá chung của các cổ phiếu trên sàn TP.HCM (HOSE)."),
    ("Fed", "Ngân hàng Trung ương Mỹ, quyết định lãi suất đồng USD."),
    ("DXY", "Chỉ số đo sức mạnh của USD so với 6 đồng tiền lớn."),
    ("Khối ngoại", "Nhà đầu tư nước ngoài. \"Bán ròng\" là bán nhiều hơn mua."),
    ("Thanh khoản", "Lượng cổ phiếu (hoặc tiền) được mua bán trong phiên. Thanh khoản cao là thị trường sôi động."),
    ("Margin", "Tiền vay công ty chứng khoán để mua cổ phiếu. Lời lỗ đều bị khuếch đại."),
    ("Giải chấp", "Công ty chứng khoán tự bán cổ phiếu của người vay khi giá giảm quá mức cho phép."),
    ("Đường trung bình", "Giá trung bình của N phiên gần nhất, dùng để xem xu hướng tăng hay giảm."),
    ("RSI", "Thang 0 đến 100 đo đà tăng giảm gần đây. Trên 70 là mua quá đà, dưới 30 là bán quá đà."),
    ("Phái sinh", "Hợp đồng đặt cược giá chỉ số VN30 ở một ngày trong tương lai."),
    ("PMI", "Chỉ số khảo sát nhà máy. Trên 50 là sản xuất đang mở rộng."),
    ("FDI", "Vốn doanh nghiệp nước ngoài đầu tư trực tiếp (xây nhà máy, góp vốn) vào Việt Nam."),
    ("Tỷ trọng", "Phần trăm tiền đầu tư đang nằm trong cổ phiếu. Đèn chỉ gợi ý tăng giảm tỷ trọng, không mua hết hay bán hết."),
]


def hop_hoi(gt):
    if not gt:
        return ""
    la, vi, mau = gt
    return (f'<details class="hoi"><summary aria-label="Giải thích chỉ số này">?</summary>'
            f'<p><b>Là gì:</b> {e(la)}</p><p><b>Vì sao quan trọng:</b> {e(vi)}</p><p><b>Màu:</b> {e(mau)}</p></details>')


def noi_danh_sach(ds):
    return ds[0] if len(ds) == 1 else ", ".join(ds[:-1]) + " và " + ds[-1]


def cau_tom_tat(ket_qua):
    """Một đoạn lời thường, ghép từ đúng màu của 8 chỉ số chính."""
    theo_mau = {m: [TEN_NGAN[ma] for ma, k in ket_qua.items() if k["mau"] == m] for m in (XANH, VANG, DO)}
    cau = [f"Hôm nay {len(theo_mau[XANH])}/8 chỉ số chính ở mức tốt."]
    if theo_mau[DO]:
        cau.append(f"Đáng lo nhất: {noi_danh_sach(theo_mau[DO])}.")
    if theo_mau[VANG]:
        cau.append(f"Cần để ý: {noi_danh_sach(theo_mau[VANG])}.")
    dg = ket_qua["dinh_gia"]["mau"]
    if dg:
        cau.append({XANH: "Cổ phiếu đang rẻ so với trung bình nhiều năm.",
                    VANG: "Giá cổ phiếu đang quanh hoặc trên mức trung bình nhiều năm.",
                    DO: "Cổ phiếu đang đắt so với trung bình nhiều năm."}[dg])
    return " ".join(cau)


HUONG_DAN = """<details class="the hd"><summary><b>Mới xem lần đầu? Bấm để đọc hướng dẫn 1 phút</b></summary>
<ol><li><b>Nhìn đèn lớn.</b> Xanh: thị trường thuận lợi. Vàng: nên thận trọng. Đỏ: nên giảm rủi ro.</li>
<li><b>Đọc câu hành động gợi ý</b> ngay dưới đèn. Đèn chỉ gợi ý tăng hay giảm <i>tỷ trọng</i> cổ phiếu, không bảo mua hết hay bán hết.</li>
<li><b>Muốn biết vì sao</b> thì xem từng thẻ chỉ số bên dưới. Bấm nút <span class="nut">?</span> trên thẻ để đọc giải thích.</li></ol>
<p class="mo">Đèn tổng chấm từ 8 chỉ số chính, mỗi chỉ số 0 đến 2 điểm (xanh 0, vàng 1, đỏ 2). Đèn chỉ đổi màu khi
hai tuần liên tiếp cho cùng kết quả, để tránh mua bán theo tin nhiễu.</p></details>"""

TIN_CAY = """<details class="the tin"><summary><b>Đèn này đáng tin đến đâu?</b></summary>
<p>Ngày 16/12/2026 đèn được thử lại trên dữ liệu thật từ 3/2019 đến 12/2026 (405 tuần, 7 nhịp VN-Index giảm từ 10% trở lên).
Chỉ thử được 4 trên 8 chỉ số, vì 4 chỉ số nhập tay không có số liệu lịch sử tự động.</p>
<ul><li><b>Đèn chưa báo trước được các nhịp giảm.</b> Trong các nhịp giảm, tỷ trọng cổ phiếu theo đèn trung bình 56%, gần như lúc bình thường (57%).</li>
<li>Chỉ riêng <b>Fed và đồng USD</b> có ích: sau các tuần đỏ, VN-Index 3 tháng sau trung bình giảm 1,8%; sau tuần xanh tăng 2,9%.</li>
<li><b>Khối ngoại</b> cho kết quả ngược: sau tuần đỏ thị trường lại tăng nhiều hơn.</li></ul>
<p>Vì vậy hãy dùng đèn để <b>giữ kỷ luật</b> (không vay margin khi đèn vàng, không dồn hết tiền khi đèn đỏ), không phải để đoán đỉnh đáy.
<a href="qua-khu.html">Xem biểu đồ thử với quá khứ</a>.</p></details>"""


def tu_dien():
    return ('<details class="the"><summary><b>Từ điển nhỏ</b></summary><dl>'
            + "".join(f"<dt>{e(a)}</dt><dd>{e(b)}</dd>" for a, b in TU_DIEN) + "</dl></details>")


def the_chi_so(ten, k, bay_gio, gt=None):
    cu = k["ngay"] and (bay_gio.date() - k["ngay"]).days > k["han"]
    nguon = f'Nguồn: <a href="{e(k["url"])}">{e(k["nguon"])}</a> · số ngày {ngay_vn(k["ngay"])}' if k["ngay"] else ""
    mau = cham_mau(k["mau"]) if k["mau"] or not k["ngay"] else cham_mau(None, "Theo dõi")
    return (f'<div class="the"><div class="dau-the"><div>{mau}<span class="ten-the">{e(ten)}</span></div>{hop_hoi(gt)}</div>'
            f'<div class="so">{e(k["so"])}</div>'
            + (f'<div class="phu">{e(k["phu"])}</div>' if k.get("phu") else "")
            + f'<div class="mo">{e(k["ly_do"])}</div>{bieu_do(k["chuoi"])}'
            f'<div class="mo">{nguon}{" · nhập tay" if k.get("tay") else ""}'
            f'{" · <b>SỐ ĐÃ CŨ, cần cập nhật</b>" if cu else ""}</div></div>')


def phan_bo_sung(nhom, bay_gio):
    mau = [k["mau"] for ds in nhom.values() for _, k in ds]
    ra = (f'<h2>Chỉ số bổ sung (không cộng vào 16 điểm)</h2><div class="the dem">'
          f'{cham_mau(DO, f"{mau.count(DO)} đỏ")}{cham_mau(VANG, f"{mau.count(VANG)} vàng")}'
          f'{cham_mau(XANH, f"{mau.count(XANH)} xanh")}<span class="mo">trên {len(mau)} chỉ số</span></div>')
    for ten_nhom, ds in nhom.items():
        ra += f'<h2>{e(ten_nhom)}</h2><div class="luoi">' + "".join(the_chi_so(t, k, bay_gio, GIAI_THICH.get(t)) for t, k in ds) + "</div>"
    return ra


def dung_trang(ket_qua, diem, moi, xac_nhan, nhat_ky, tay, bay_gio, nhom):
    du = moi is not None
    canh = du and all(ket_qua[m]["mau"] == DO for m in BAO_SOM)
    the = [the_chi_so(TEN[ma] + (" · báo sớm" if ma in BAO_SOM else ""), k, bay_gio, GIAI_THICH[ma])
           for ma, k in ket_qua.items()]
    t = tay["ty_trong"]
    if du:
        lop = {XANH: "xanh", VANG: "vang", DO: "do"}
        bong = "".join(f'<i class="bong {lop[m]}{" bat" if m == xac_nhan else ""}"></i>' for m in (DO, VANG, XANH))
        vi_tri = (diem + 0.5) / 17 * 100
        dau = (f'<section class="the hero"><div class="cot-den" aria-hidden="true">{bong}</div><div>'
               f'<div class="den-ten">Đèn {xac_nhan.lower()} <span class="mo">· {diem}/16 điểm</span></div>'
               f'<div class="thanh" role="img" aria-label="Điểm {diem} trên 16"><span class="v-xanh" style="flex:5"></span>'
               f'<span class="v-vang" style="flex:5"></span><span class="v-do" style="flex:7"></span>'
               f'<i class="kim" style="left:{vi_tri:.1f}%"></i></div>'
               f'<div class="mo">Xanh 0–4 · Vàng 5–9 · Đỏ 10–16</div>'
               f'<div class="hanh-dong">{e(HANH_DONG[xac_nhan])}</div>'
               f'<p class="tom">{e(cau_tom_tat(ket_qua))}</p>'
               f'<div class="mo">Ví dụ tỷ trọng (chưa phải của bạn): tối đa {t["toi_da"]}% cổ phiếu; khi đèn đỏ giảm còn {t["khi_do"]}%.</div>'
               + (f'<div class="mo">Kỳ này chấm ra đèn {moi}, chờ kỳ sau xác nhận.</div>' if moi != xac_nhan else "")
               + "</div></section>")
    else:
        dau = '<div class="the hero-loi"><b>Chưa đủ dữ liệu</b><div>Có nguồn chưa lấy được, chạy lại sau.</div></div>'
    dong = "".join(f'<tr><td>{e(d["tuan"])}</td><td>{d["diem"]}</td><td>{cham_mau(d["den"])}</td>'
                   f'<td>{cham_mau(d["den_xac_nhan"])}</td></tr>' for d in reversed(nhat_ky[-12:]))
    ds = dict(tay["dau_hieu"])
    dg = ket_qua["dinh_gia"]["mau"]
    ds["Định giá thấp hơn trung bình lịch sử"] = None if dg is None else dg == XANH
    hieu = "".join(f'<tr><td>{e(a)}</td><td>{"Chưa đánh giá" if b is None else "Có" if b else "Không"}</td></tr>'
                   for a, b in ds.items())
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Đèn giao thông thị trường</title>
<style>{KIEU}</style></head><body><main>
<h1>Đèn giao thông thị trường</h1>
<p class="mo">Cập nhật lúc {bay_gio:%H:%M} ngày {ngay_vn(bay_gio.date())} (giờ Việt Nam). Số liệu theo lần cập nhật này, không chạy từng giây.</p>
{dau}
{HUONG_DAN}
{'<div class="the canh">CẢNH BÁO NẶNG: cả ba chỉ số báo sớm đều đỏ.</div>' if canh else ''}
{TIN_CAY}
<h2>8 chỉ số chính</h2><div class="luoi">{''.join(the)}</div>
{phan_bo_sung(nhom, bay_gio)}
<h2>Nhật ký theo tuần</h2><div class="the"><table><tr><th>Tuần</th><th>Điểm</th><th>Đèn chấm</th><th>Đèn xác nhận</th></tr>{dong}</table></div>
<h2>Dấu hiệu bổ sung (không cộng điểm)</h2><div class="the"><table>{hieu}</table></div>
<h2>Từ điển</h2>{tu_dien()}
<p class="mo">Xanh 0–4 điểm, Vàng 5–9, Đỏ 10–16. Ngưỡng chấm từng chỉ số là giả định ban đầu; xem phần "Đèn này đáng tin đến đâu" ở trên.
Đèn chỉ nhắc kỷ luật, không dự báo đỉnh đáy, không phải lời khuyên đầu tư. Quyết định mua bán là của bạn.</p>
</main><script>{KICH_BAN}</script></body></html>"""


def main():
    bay_gio = dt.datetime.now(GIO_VN)
    tay = json.loads((GOC / "so-lieu-tay.json").read_text(encoding="utf-8"))
    ket_qua = thu_thap(tay, bay_gio)
    mau = [k["mau"] for k in ket_qua.values()]
    nhat_ky_csv = GOC / "nhat-ky.csv"
    if None in mau:
        diem = moi = xac_nhan = None
        nhat_ky = []
        if nhat_ky_csv.exists():
            with nhat_ky_csv.open(encoding="utf-8-sig", newline="") as f:
                nhat_ky = list(csv.DictReader(f))
    else:
        diem = sum(DIEM[m] for m in mau)
        moi = den_tong(diem)
        xac_nhan, nhat_ky = ghi_nhat_ky(nhat_ky_csv, ket_qua, diem, bay_gio)
        bao_doi_den(xac_nhan, diem)
    trang = GOC / "trang.html"
    trang.write_text(dung_trang(ket_qua, diem, moi, xac_nhan, nhat_ky, tay, bay_gio,
                              bo_sung(tay, bay_gio)), encoding="utf-8")
    for ma, k in ket_qua.items():
        print(f"{k['mau'] or '?':5} {TEN[ma]}: {k['so']} | {k['ly_do']}")
    print(f"Tổng: {diem} điểm, đèn xác nhận: {xac_nhan}\nĐã tạo {trang}")


if __name__ == "__main__":
    main()
