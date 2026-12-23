// Arayüzdeki terimlerin sade açıklamaları: "?" ipuçları ve Sözlük penceresi aynı metni kullanır.
// Hedef okuyucu: yazılım mimarisine yeni başlayan bir öğrenci.

export const GLOSSARY = {
  file: {
    term: 'Dosya',
    text: 'Projedeki bir kaynak kod dosyası. Haritadaki her kutu bir dosyadır; tıklayınca içindeki sınıf ve fonksiyonlar açılır.'
  },
  class: {
    term: 'Sınıf',
    text: 'Veriyi ve o veri üzerinde çalışan fonksiyonları bir arada tutan yapı (ör. Order, UserService).'
  },
  function: {
    term: 'Fonksiyon',
    text: 'Belirli bir işi yapan kod parçası. Sınıfın içindekilere metot da denir.'
  },
  edge: {
    term: 'Bağlantı',
    text: 'İki yapı arasındaki bağımlılık: biri ötekini çağırıyor, kullanıyor, ondan türüyor ya da onu içe aktarıyor. Haritadaki çizgilerdir.'
  },
  endpoint: {
    term: 'Uç nokta (endpoint)',
    text: 'Bir servisin dışarıya açtığı adres, ör. GET /api/users. Ön yüz ya da başka bir servis bu adrese HTTP isteği göndererek veriyi alır.'
  },
  client_call: {
    term: 'İstemci çağrısı',
    text: 'Kodun bir uç noktaya HTTP isteği gönderdiği yer, ör. fetch("/api/users"). CodeMap bu çağrıyı doğru uç noktaya bağlar; böylece diller arası bağımlılık görünür.'
  },
  entity: {
    term: 'Veri varlığı',
    text: 'Bir veritabanı tablosuna karşılık gelen sınıf (ör. JPA @Entity, Django modeli). Sınıf değişirse tablo da etkilenir.'
  },
  table: {
    term: 'Tablo',
    text: 'Veritabanındaki bir tablo. Kodun hangi yerde tabloya yazdığı, hangi yerde okuduğu gösterilir.'
  },
  column: {
    term: 'Kolon',
    text: 'Bir tablonun sütunu (ör. users.email).'
  },
  impact: {
    term: 'Etki',
    text: 'Bir yapıyı değiştirirseniz bozulabilecek ya da yeniden sınanması gereken diğer yapılar. Seçtiğiniz yapıya doğrudan ya da dolaylı olarak bağımlı olanlardır.'
  },
  risk: {
    term: 'Risk puanı',
    text: 'Etkilenen yapının ne kadar güçlü etkilendiğinin tahmini: yakın ve güçlü bağlar (çağrı, API) yüksek, uzak ve zayıf bağlar düşük puan alır. Yüksek risk önce kontrol edilmelidir.'
  },
  accuracy: {
    term: 'Tahmin güveni',
    text: 'CodeMap\'in tahminleri bu reponun geçmişiyle sınanır: bir dosya değiştiğinde aynı commit\'te değişen diğer dosyalar ne kadar doğru bulunuyor? Yüzde ne kadar yüksekse tahmin o kadar güvenilir.'
  },
  commit: {
    term: 'Commit',
    text: 'Git\'te kaydedilmiş bir değişiklik. İki commit karşılaştırılınca aradaki değişikliğin etkisi hesaplanır.'
  },
  cycle: {
    term: 'Döngüsel bağımlılık',
    text: 'A dosyası B\'ye, B de (doğrudan ya da dolaylı) A\'ya bağlı. Böyle dosyalar birlikte değişmek zorunda kalır; bakımı zorlaştırır.'
  },
  complexity: {
    term: 'Karmaşıklık',
    text: 'Bir fonksiyondaki karar noktası sayısı (if, for, while, case...). 10\'un üstü anlaşılması ve test edilmesi zor kod demektir. (Döngüsel karmaşıklık, CC)'
  },
  dependents: {
    term: 'Bağımlı yapı sayısı',
    text: 'Bu yapıyı kullanan başka yapı sayısı. Ne kadar çoksa, onu değiştirmek o kadar çok yeri etkiler.'
  },
  risky_file: {
    term: 'Değişmesi riskli dosya',
    text: 'Hem çok kullanılan hem de karmaşık dosyalar. Puan = buna bağlı dosya sayısı × toplam karmaşıklık.'
  },
  god_class: {
    term: 'Aşırı büyük sınıf (God Class)',
    text: 'Çok fazla iş yapan, başka sınıfların verisine sıkça erişen ve kendi içinde dağınık bir sınıf. Bölünmesi önerilir.'
  },
  depth: {
    term: 'Bağımlılık derinliği',
    text: 'Dosyalar arasındaki en uzun bağımlılık zinciri. Derin zincirlerde bir değişiklik uzaklara yayılabilir.'
  },
  module: {
    term: 'Modül kümesi',
    text: 'Birbirine yoğun bağlı dosya grupları; klasör yapısından bağımsız, bağlantılardan bulunur (Louvain topluluk tespiti).'
  },
  distance: {
    term: 'Ana diziye uzaklık',
    text: 'Bir paketin dengesi: hem çok kullanılıp hem de soyut olmayan paketler değişime kırılgandır (0 ideal, 1 en kötü). I = kararsızlık, A = soyutluk.'
  },
  violation: {
    term: 'Kural ihlali',
    text: 'architecture.yml dosyasındaki katman kurallarına aykırı bağımlılık (ör. arayüz katmanının veritabanına doğrudan erişmesi).'
  },
  grouping: {
    term: 'Gruplama',
    text: 'Büyük projelerde dosyalar klasöre ya da modül kümesine göre kutulara toplanır; bir kutuya tıklayınca içi açılır.'
  },
  layers: {
    term: 'Katman şeritleri',
    text: 'Dosyalar mimari katmanlarına göre soldan sağa sütunlara dizilir: Testler, Arayüz, Giriş (API), İş mantığı, Veri erişimi, Model, Altyapı, Veritabanı. Sağlıklı bir mimaride bağımlılıklar soldan sağa akar; sağdaki bir katmanın soldakini kullanması (ör. modelin servisi çağırması) kırmızı kesikli çizgiyle gösterilir.'
  }
};
