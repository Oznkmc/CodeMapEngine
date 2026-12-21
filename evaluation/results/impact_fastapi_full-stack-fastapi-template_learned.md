## github.com/fastapi/full-stack-fastapi-template (current_graph+learned)

Baş commit `19245037`, 2026-12-21. Zamansal bölme: eğitim 27 commit / 99 sorgu (3221 örnek), sınama 27 commit / 127 sorgu. Tüm yöntemler sınama sorgularında.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 18.9 | 10.7 | 6.3 | 13.6 | 16.5 | 12.7 | 23.1 | 18.7 | 16.7 | 4.1 |
| Ağırlıksız erişilebilirlik | 17.3 | 10.7 | 6.9 | 13.6 | 17.6 | 12.0 | 22.8 | 19.0 | 16.6 | 4.3 |
| Yalnızca import grafı | 18.9 | 9.9 | 6.5 | 11.2 | 15.2 | 11.1 | 22.3 | 16.0 | 17.2 | 3.6 |
| Aynı klasör | 44.1 | 42.5 | 36.9 | 31.1 | 52.4 | 47.1 | 53.4 | 100.0 | 3.8 | 150.0 |
| Yalnızca birlikte değişim | 29.9 | 21.4 | 15.9 | 24.5 | 33.5 | 25.1 | 38.5 | 42.8 | 19.0 | 8.9 |
| Öğrenen (yalnızca statik) | 46.5 | 44.7 | 37.7 | 34.4 | 58.5 | 48.0 | 57.7 | 91.5 | 12.4 | 43.5 |
| Öğrenen (statik + geçmiş) | 50.4 | 40.3 | 30.6 | 37.5 | 54.0 | 46.6 | 61.8 | 91.5 | 12.4 | 43.5 |

Değerler yüzde.

**Model katsayıları** (standart sapma başına; pozitif: birlikte değişmeyi artırır):

| Özellik | Statik + geçmiş | Yalnızca statik |
|---|---|---|
| Ağırlıklı etki skoru | -0.12 | -0.15 |
| Erişilebilirlik (1 / (1 + uzaklık)) | +0.48 | +0.54 |
| Import grafında erişilebilirlik | -0.12 | -0.15 |
| Tohum adaya bağımlı (ters yön) | +0.11 | +0.15 |
| Kardeş (ortak bağımlılık / bağımlı) | +0.40 | +0.46 |
| Yol ortaklığı oranı | +0.43 | +0.42 |
| Aynı klasör | +0.15 | +0.19 |
| Geçmişte birlikte değişme oranı | +0.26 | — |
| Geçmişte birlikte değişme sayısı (log) | -0.17 | — |
| Adayın değişme sıklığı (log) | +0.40 | — |
| Aynı dil | +0.09 | +0.07 |
| Tohumun geçmişi var | -0.22 | — |

