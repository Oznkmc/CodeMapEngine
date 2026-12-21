## github.com/dotnet/eshop (current_graph+learned)

Baş commit `f75cb1d7`, 2026-12-21. Zamansal bölme: eğitim 34 commit / 203 sorgu (6877 örnek), sınama 34 commit / 209 sorgu. Tüm yöntemler sınama sorgularında.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 13.4 | 7.9 | 4.3 | 7.7 | 8.0 | 5.7 | 19.4 | 8.2 | 14.1 | 2.3 |
| Ağırlıksız erişilebilirlik | 15.8 | 8.1 | 4.3 | 7.8 | 8.1 | 5.9 | 21.4 | 8.2 | 14.1 | 2.3 |
| Yalnızca import grafı | 0.5 | 0.2 | 0.1 | 0.1 | 0.1 | 0.1 | 0.5 | 0.1 | 0.5 | 0.0 |
| Aynı klasör | 37.8 | 26.5 | 21.1 | 15.1 | 22.8 | 24.5 | 46.4 | 100.0 | 1.6 | 554.0 |
| Yalnızca birlikte değişim | 25.8 | 16.3 | 11.7 | 17.4 | 22.4 | 15.8 | 32.9 | 26.9 | 11.4 | 10.8 |
| Öğrenen (yalnızca statik) | 42.6 | 29.9 | 24.0 | 18.9 | 29.1 | 26.8 | 53.2 | 65.5 | 11.6 | 48.9 |
| Öğrenen (statik + geçmiş) | 50.7 | 36.6 | 29.1 | 28.6 | 41.7 | 34.6 | 64.0 | 65.5 | 11.6 | 48.9 |

Değerler yüzde.

**Model katsayıları** (standart sapma başına; pozitif: birlikte değişmeyi artırır):

| Özellik | Statik + geçmiş | Yalnızca statik |
|---|---|---|
| Ağırlıklı etki skoru | +0.02 | -0.07 |
| Erişilebilirlik (1 / (1 + uzaklık)) | +0.26 | +0.36 |
| Import grafında erişilebilirlik | +0.03 | +0.03 |
| Tohum adaya bağımlı (ters yön) | -0.03 | -0.06 |
| Kardeş (ortak bağımlılık / bağımlı) | +0.10 | +0.10 |
| Yol ortaklığı oranı | +0.61 | +0.51 |
| Aynı klasör | +0.39 | +0.43 |
| Geçmişte birlikte değişme oranı | +0.27 | — |
| Geçmişte birlikte değişme sayısı (log) | +0.19 | — |
| Adayın değişme sıklığı (log) | +0.23 | — |
| Aynı dil | +1.00 | +1.07 |
| Tohumun geçmişi var | -0.45 | — |

