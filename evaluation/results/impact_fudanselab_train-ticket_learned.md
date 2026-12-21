## github.com/fudanselab/train-ticket (current_graph+learned)

Baş commit `313886e9`, 2026-12-21. Zamansal bölme: eğitim 22 commit / 175 sorgu (6116 örnek), sınama 23 commit / 214 sorgu. Tüm yöntemler sınama sorgularında.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 16.8 | 11.7 | 6.8 | 7.1 | 8.1 | 5.2 | 24.2 | 9.4 | 9.4 | 10.0 |
| Ağırlıksız erişilebilirlik | 16.8 | 12.4 | 7.1 | 7.9 | 8.7 | 5.3 | 24.7 | 9.4 | 9.3 | 10.8 |
| Yalnızca import grafı | 10.8 | 5.4 | 2.9 | 2.6 | 2.8 | 1.9 | 13.9 | 2.9 | 9.5 | 1.9 |
| Aynı klasör | 54.2 | 46.0 | 31.4 | 23.0 | 31.3 | 28.4 | 59.9 | 100.0 | 1.8 | 704.0 |
| Yalnızca birlikte değişim | 8.4 | 6.1 | 4.5 | 3.0 | 4.3 | 3.0 | 13.6 | 7.4 | 6.6 | 9.4 |
| Öğrenen (yalnızca statik) | 55.1 | 41.8 | 31.0 | 22.0 | 30.7 | 25.9 | 61.6 | 41.0 | 8.5 | 55.4 |
| Öğrenen (statik + geçmiş) | 47.2 | 38.8 | 27.8 | 18.9 | 26.1 | 22.9 | 57.8 | 41.0 | 8.5 | 55.4 |

Değerler yüzde.

**Model katsayıları** (standart sapma başına; pozitif: birlikte değişmeyi artırır):

| Özellik | Statik + geçmiş | Yalnızca statik |
|---|---|---|
| Ağırlıklı etki skoru | +0.41 | +0.36 |
| Erişilebilirlik (1 / (1 + uzaklık)) | -0.03 | -0.06 |
| Import grafında erişilebilirlik | +0.07 | +0.10 |
| Tohum adaya bağımlı (ters yön) | +0.10 | +0.19 |
| Kardeş (ortak bağımlılık / bağımlı) | +0.23 | +0.33 |
| Yol ortaklığı oranı | +1.20 | +0.89 |
| Aynı klasör | -0.29 | -0.17 |
| Geçmişte birlikte değişme oranı | -0.02 | — |
| Geçmişte birlikte değişme sayısı (log) | +0.43 | — |
| Adayın değişme sıklığı (log) | +0.60 | — |
| Aynı dil | +0.00 | -0.22 |
| Tohumun geçmişi var | -0.40 | — |

