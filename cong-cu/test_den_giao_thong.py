import datetime as dt
import unittest

import den_giao_thong as d


class QuyTac(unittest.TestCase):
    def test_nguong_den_tong_giong_excel(self):
        self.assertEqual([d.den_tong(x) for x in (0, 4, 5, 9, 10, 16)],
                         [d.XANH, d.XANH, d.VANG, d.VANG, d.DO, d.DO])

    def test_doi_den_can_hai_ky(self):
        self.assertEqual(d.den_xac_nhan(d.DO, d.XANH, d.XANH), d.XANH)
        self.assertEqual(d.den_xac_nhan(d.DO, d.DO, d.XANH), d.DO)
        self.assertEqual(d.den_xac_nhan(d.VANG, None, None), d.VANG)

    def test_on(self):
        self.assertEqual([d.cham_on(x) for x in (3.9, 4, 5.99, 6)], [d.XANH, d.VANG, d.VANG, d.DO])

    def test_ty_gia(self):
        self.assertEqual(d.cham_ty_gia(0, 0.5), d.XANH)
        self.assertEqual(d.cham_ty_gia(0.5, 2), d.VANG)
        self.assertEqual(d.cham_ty_gia(2.5, 2.5), d.DO)

    def test_dong_tien(self):
        self.assertEqual(d.cham_dong_tien(100, -500, 1.0, 1), d.XANH)
        self.assertEqual(d.cham_dong_tien(-100, -500, 1.0, 1), d.VANG)
        self.assertEqual(d.cham_dong_tien(-600, -500, 1.0, 1), d.DO)
        self.assertEqual(d.cham_dong_tien(100, -500, 0.8, 2), d.DO)

    def test_chi_so_bo_sung(self):
        self.assertEqual([d.theo_nguong(x, 20, 30) for x in (19, 20, 30)], [d.XANH, d.VANG, d.DO])
        self.assertEqual(d.rsi(list(range(30))), 100.0)
        self.assertAlmostEqual(d.sut_tu_dinh([100, 200, 150]), -25)
        self.assertEqual(d.the_so(1234.5, 1), "1.234,5")

    def test_bo_nhom(self):
        # thị trường: vốn hóa 100, lợi nhuận 10, vốn chủ 50; nhóm: vốn hóa 40, lợi nhuận 1, vốn chủ 10
        pe, pb, ty = d.bo_nhom(100, 10, 2, [(40, 40, 4)])
        self.assertAlmostEqual(pe, 60 / 9)
        self.assertAlmostEqual(pb, 60 / 40)
        self.assertAlmostEqual(ty, 40)

    def test_moi_chi_so_chinh_co_giai_thich(self):
        for ma in d.TEN:
            self.assertEqual(len(d.GIAI_THICH[ma]), 3)
            self.assertIn(ma, d.TEN_NGAN)

    def test_cau_tom_tat(self):
        kq = {ma: {"mau": d.XANH} for ma in d.TEN}
        kq["fed"]["mau"] = d.DO
        kq["on"]["mau"] = d.VANG
        kq["dong_tien"]["mau"] = d.VANG
        cau = d.cau_tom_tat(kq)
        self.assertIn("5/8", cau)
        self.assertIn("Đáng lo nhất: Fed và đồng USD.", cau)
        self.assertIn("lãi suất qua đêm và dòng tiền khối ngoại", cau)
        self.assertIn("rẻ", cau)

    def test_doi_phan_tram(self):
        chuoi = [(dt.date(2026, 1, 1), 100), (dt.date(2026, 2, 1), 110)]
        self.assertAlmostEqual(d.doi_phan_tram(chuoi, 28), 10)


if __name__ == "__main__":
    unittest.main()
