## github.com/spring-petclinic/spring-petclinic-microservices (exact)

Baş commit `68549f19`, 2026-12-21. 708 commit okundu, 112 commit ölçüldü (19 tanesinde 2'den az, 0 tanesinde 20'den fazla kaynak dosya değişmiş, 577 tanesi ön elemede ya da ebeveyn analizinde düştü); 583 sorgu.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 18.7 | 10.1 | 6.2 | 9.7 | 11.7 | 8.6 | 22.9 | 13.0 | 14.6 | 3.5 |
| Ağırlıksız erişilebilirlik | 17.3 | 10.2 | 6.1 | 9.5 | 11.4 | 8.1 | 22.1 | 13.0 | 14.5 | 3.7 |
| Yalnızca import grafı | 7.7 | 3.4 | 2.0 | 3.0 | 3.5 | 2.6 | 9.4 | 4.1 | 7.4 | 1.3 |
| Aynı klasör | 48.7 | 41.5 | 31.8 | 36.2 | 52.3 | 46.0 | 61.8 | 100.0 | 11.7 | 73.7 |

Değerler yüzde. Kapsama: tahmin kümesinin tamamının duyarlılığı.

**Risk sınıfına göre isabet (CIG):**

| Risk | Tahmin | Birlikte değişen | Oran |
|---|---|---|---|
| Yüksek | 1080 | 268 | 24.8 |
| Orta | 560 | 101 | 18.0 |
| Düşük | 420 | 50 | 11.9 |

**Birlikte değişen çiftlerin grafla ilişkisi:**

| İlişki | Çift | Oran |
|---|---|---|
| Tohuma bağımlı (etki yönü) | 419 | 10.7 |
| Tohumun bağımlılığı (ters yön) | 444 | 11.4 |
| Kardeş (ortak bağımlılık / bağımlı) | 952 | 24.4 |
| Graf bağı yok | 2089 | 53.5 |

