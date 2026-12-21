## github.com/spring-petclinic/spring-petclinic-microservices (current_graph+learned)

Baş commit `68549f19`, 2026-12-21. Zamansal bölme: eğitim 17 commit / 88 sorgu (2939 örnek), sınama 17 commit / 95 sorgu. Tüm yöntemler sınama sorgularında.

| Yöntem | P@1 | P@5 | P@10 | R@5 | R@10 | MAP | MRR | Kapsama | Kesinlik | Ort. tahmin |
|---|---|---|---|---|---|---|---|---|---|---|
| Ağırlıklı etki (CodeMap) | 29.5 | 14.9 | 8.8 | 12.9 | 14.4 | 11.6 | 35.1 | 14.5 | 24.3 | 2.4 |
| Ağırlıksız erişilebilirlik | 29.5 | 15.2 | 8.8 | 13.0 | 14.4 | 11.0 | 35.3 | 14.5 | 24.2 | 2.4 |
| Yalnızca import grafı | 10.5 | 5.3 | 2.6 | 4.5 | 4.5 | 3.3 | 14.6 | 4.5 | 11.7 | 0.7 |
| Aynı klasör | 36.8 | 36.0 | 32.4 | 25.6 | 44.2 | 37.2 | 55.1 | 100.0 | 9.3 | 87.0 |
| Yalnızca birlikte değişim | 33.7 | 21.9 | 17.0 | 17.3 | 24.3 | 18.2 | 41.2 | 31.5 | 18.9 | 9.3 |
| Öğrenen (yalnızca statik) | 40.0 | 37.0 | 32.6 | 30.0 | 45.4 | 36.3 | 56.9 | 77.8 | 13.8 | 44.1 |
| Öğrenen (statik + geçmiş) | 53.7 | 35.2 | 27.3 | 29.0 | 43.9 | 39.0 | 65.2 | 77.8 | 13.8 | 44.1 |

Değerler yüzde.

**Model katsayıları** (standart sapma başına; pozitif: birlikte değişmeyi artırır):

| Özellik | Statik + geçmiş | Yalnızca statik |
|---|---|---|
| Ağırlıklı etki skoru | -0.07 | -0.12 |
| Erişilebilirlik (1 / (1 + uzaklık)) | +0.11 | +0.20 |
| Import grafında erişilebilirlik | +0.10 | +0.07 |
| Tohum adaya bağımlı (ters yön) | +0.03 | -0.13 |
| Kardeş (ortak bağımlılık / bağımlı) | +0.36 | +0.48 |
| Yol ortaklığı oranı | +0.09 | +0.02 |
| Aynı klasör | +0.24 | +0.25 |
| Geçmişte birlikte değişme oranı | +0.11 | — |
| Geçmişte birlikte değişme sayısı (log) | +0.10 | — |
| Adayın değişme sıklığı (log) | +0.60 | — |
| Aynı dil | +1.78 | +1.94 |
| Tohumun geçmişi var | -0.58 | — |

