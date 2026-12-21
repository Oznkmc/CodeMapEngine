## github.com/fastapi/full-stack-fastapi-template (exact)

Baş commit `19245037`, 2026-12-21. 1000 commit okundu, 59 commit ölçüldü (4 tanesinde 2'den az, 0 tanesinde 20'den fazla kaynak dosya değişmiş, 937 tanesi ön elemede ya da ebeveyn analizinde düştü); 226 sorgu.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 19.5 | 9.0 | 5.5 | 12.4 | 15.4 | 11.5 | 24.7 | 18.1 | 15.4 | 5.2 |
| Ağırlıksız erişilebilirlik | 19.0 | 9.5 | 5.9 | 13.1 | 16.2 | 11.6 | 25.4 | 18.5 | 13.0 | 6.5 |
| Yalnızca import grafı | 19.5 | 8.8 | 5.5 | 11.4 | 14.4 | 10.9 | 23.9 | 16.4 | 12.0 | 6.0 |
| Aynı klasör | 31.9 | 24.4 | 20.8 | 27.7 | 43.6 | 31.9 | 43.9 | 100.0 | 3.8 | 121.3 |

Değerler yüzde. Kapsama: tahmin kümesinin tamamının duyarlılığı.

**Risk sınıfına göre isabet (CIG):**

| Risk | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 421 | 75 | 17.8 |
| Orta | 364 | 53 | 14.6 |
| Düşük | 397 | 19 | 4.8 |

**Birlikte değişen çiftlerin grafla ilişkisi:**

| İlişki | Çift | Oran |
|---|---|---|
| Tohuma bağımlı (etki yönü) | 152 | 15.2 |
| Tohumun bağımlılığı (ters yön) | 183 | 18.3 |
| Kardeş (ortak bağımlılık / bağımlı) | 382 | 38.1 |
| Graf bağı yok | 285 | 28.4 |

