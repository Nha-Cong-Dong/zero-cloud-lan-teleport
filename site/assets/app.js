(function () {
  "use strict";

  var SCREENS = {
    receive: {
      en: { src: "assets/screens/en-receive-prompt.png", alt: "ZCL Teleport direct chat, active file transfer progress, incoming file confirmation prompt, and device preferences panel" },
      vi: { src: "assets/screens/hoi-nhan-file.png", alt: "Màn hình trò chuyện trực tiếp, tiến độ gửi file, hộp xác nhận nhận file và bảng tùy chỉnh thiết bị của ZCL Teleport" }
    },
    web: {
      en: { src: "assets/screens/en-web-guest.png", alt: "ZCL Teleport three-column Share via browser workspace with QR code, 6-digit PIN, two-way browser chat, and upload approval" },
      vi: { src: "assets/screens/web-qr-khach.png", alt: "Trang Chia sẻ qua trình duyệt 3 cột với mã QR, mã PIN 6 số, nhắn tin hai chiều và duyệt file tải lên" }
    },
    radar: {
      en: { src: "assets/screens/en-device-discovery.png", alt: "ZCL Teleport device discovery radar showing paired and nearby machines on the local network" },
      vi: { src: "assets/screens/tim-may-moi.png", alt: "Màn hình radar tìm máy hiển thị các thiết bị đã ghép đôi và máy gần bạn đang mở ZCL Teleport" }
    },
    settings: {
      en: { src: "assets/screens/en-transfer-settings.png", alt: "ZCL Teleport file transfer settings showing Smart Delta transfer, smart receive routing, and auto-push watch folders" },
      vi: { src: "assets/screens/tu-dong-hoa-cai-dat.png", alt: "Trang cài đặt truyền file hiển thị truyền thông minh phần thay đổi, tự phân loại file nhận và cổng đẩy tự động" }
    }
  };

  var SCREEN_ORDER = ["receive", "web", "radar", "settings"];

  var DEMO_PHASES = {
    en: [
      {
        pct: 46, warn: false, paused: false, done: false,
        speed: "94 MB/s",
        status: "Streaming over LAN · 4 TCP streams",
        badge: "TLS 1.3 encrypted",
        spark: "M0,18 L16,13 L32,14 L48,9 L64,10 L80,6 L96,8 L118,5"
      },
      {
        pct: 85, warn: true, paused: true, done: false,
        speed: "0 MB/s",
        status: "Wi-Fi dropped at 85% · waiting",
        badge: "Progress saved on disk",
        spark: "M0,7 L18,6 L36,8 L54,21 L74,21 L96,21 L118,21"
      },
      {
        pct: 94, warn: false, paused: false, done: false,
        speed: "102 MB/s",
        status: "Reconnected · sending missing blocks",
        badge: "Auto-resuming",
        spark: "M0,21 L18,21 L34,12 L52,7 L72,5 L94,4 L118,3"
      },
      {
        pct: 100, warn: false, paused: false, done: true,
        speed: "0 B lost",
        status: "Transfer complete · 18.0 GB verified",
        badge: "SHA-256 · Merkle OK",
        spark: "M0,5 L24,5 L48,5 L72,5 L96,5 L118,5"
      }
    ],
    vi: [
      {
        pct: 46, warn: false, paused: false, done: false,
        speed: "94 MB/s",
        status: "Đang truyền thẳng qua LAN · 4 luồng TCP",
        badge: "Mã hóa TLS 1.3",
        spark: "M0,18 L16,13 L32,14 L48,9 L64,10 L80,6 L96,8 L118,5"
      },
      {
        pct: 85, warn: true, paused: true, done: false,
        speed: "0 MB/s",
        status: "Wi-Fi rớt ở 85% · đang chờ nối lại",
        badge: "Đã lưu tiến độ trên đĩa",
        spark: "M0,7 L18,6 L36,8 L54,21 L74,21 L96,21 L118,21"
      },
      {
        pct: 94, warn: false, paused: false, done: false,
        speed: "102 MB/s",
        status: "Đã nối lại · gửi tiếp phần còn thiếu",
        badge: "Tự động nối tiếp",
        spark: "M0,21 L18,21 L34,12 L52,7 L72,5 L94,4 L118,3"
      },
      {
        pct: 100, warn: false, paused: false, done: true,
        speed: "0 B mất",
        status: "Hoàn tất · đã kiểm chứng 18,0 GB",
        badge: "Khớp SHA-256 · Merkle",
        spark: "M0,5 L24,5 L48,5 L72,5 L96,5 L118,5"
      }
    ]
  };

  var VI = {
    skip: "Bỏ qua tới nội dung",
    introS1: "Đang tìm thiết bị trong LAN…",
    navLabel: "Mục chính",
    mobileNavLabel: "Trình đơn di động",
    navScreens: "Giao diện",
    navFeatures: "Tính năng",
    navHow: "Cách dùng",
    navDownload: "Tải về",
    navFaq: "Hỏi đáp",
    eyebrow: "Mã nguồn mở · Máy tính v1.18.1 · Android v2.6.1 · iOS v1.2.0",
    h1: "Gửi file hàng chục GB trong mạng LAN. <em>Không qua cloud.</em>",
    lede: "ZCL Teleport chuyển file dung lượng lớn, nhắn tin trực tiếp và đồng bộ clipboard giữa máy tính và điện thoại trong cùng mạng Wi-Fi/LAN — hoặc chia sẻ qua mã QR tới mọi trình duyệt. Không tài khoản, không máy chủ, rớt mạng hay mất điện vẫn tự nối tiếp hai chiều.",
    ctaDownload: "Tải ZCL Teleport",
    ctaSource: "Xem mã nguồn",
    ctaNote: "Phần mềm tự do theo giấy phép GPL-3.0-or-later. Có sẵn cho Windows, macOS, Linux, Android, iOS và chế độ Web khách.",
    z1: "Không tài khoản",
    z2: "Không cần Internet",
    z3: "Không theo dõi",
    demoLive: "Phiên LAN trực tiếp",
    demoPause: "Tạm dừng",
    demoPlay: "Tiếp tục",
    ph1: "1. Truyền",
    ph2: "2. Rớt Wi-Fi",
    ph3: "3. Nối tiếp",
    ph4: "4. Xác thực",
    sender: "máy gửi",
    receiver: "máy nhận",
    chipLan: "Chỉ trong LAN",
    mqLabel: "Khả năng cốt lõi",
    mq1: "Xác thực TLS 1.3 hai chiều",
    mq2: "SHA-256 · Cây Merkle",
    mq3: "Smart Delta nhanh 5,96×",
    mq4: "Tối đa 4 TB mỗi tệp",
    mq5: "Nối tiếp mất điện hai chiều",
    mq6: "Cổng Web LAN · QR / PIN",
    mq7: "Không đám mây · Không tài khoản",
    mq8: "Biên lai ký số ECDSA P-256",
    mq9: "GPL-3.0-or-later",
    whyTitle: "Hai thiết bị cách nhau 20 cm, sao phải đi vòng qua Internet?",
    whySub: "Chuyển một video hay thư mục 10 GB sang máy bên cạnh không đáng phải chờ tải lên mạng, cắm dây hay đăng nhập.",
    c1t: "Ứng dụng nhắn tin",
    c1p: "Ảnh bị nén giảm chất lượng, file lớn bị chặn và phải đăng nhập tài khoản cá nhân lên máy người khác.",
    c2t: "Lưu trữ đám mây",
    c2p: "Tải lên rồi tải về: tốn gấp đôi thời gian, gấp đôi băng thông và phụ thuộc tốc độ Internet.",
    c3t: "Ổ nhớ rời (USB)",
    c3p: "Phải tìm USB trống, dễ vướng giới hạn 4 GB của FAT32 rồi cắm, chép, rút và cắm sang máy kia.",
    c4t: "Chia sẻ thư mục mặc định",
    c4p: "Cấu hình quyền rắc rối giữa các hệ điều hành; rớt Wi-Fi giữa chừng là phải chép lại từ đầu.",
    answer: "<b>ZCL Teleport gửi thẳng từ thiết bị này sang thiết bị kia</b> qua mạng nội bộ, đạt đúng tốc độ của mạng đó. Dữ liệu nằm gọn trong mạng LAN, không đi qua bất kỳ máy chủ bên ngoài nào.",
    pathDirect: "Đi thẳng qua LAN",
    pathCloud: "Vòng qua máy chủ",
    scrTitle: "Giao diện thực tế",
    scrSub: "Nhắn tin trực tiếp kèm xác nhận nhận file ngay trong luồng, trang chia sẻ 3 cột qua trình duyệt bằng mã QR cho máy khách, radar tự tìm máy và cài đặt Smart Delta tự động hóa.",
    scrTabsLabel: "Các màn hình ứng dụng",
    tabReceive: "Nhắn tin & Gửi file",
    tabWeb: "Chia sẻ qua trình duyệt (QR)",
    tabRadar: "Radar tìm máy",
    tabSettings: "Smart Delta & Tự động hóa",
    zoomBtn: "Phóng to",
    lbPrev: "Ảnh trước",
    lbNext: "Ảnh tiếp",
    lbClose: "Đóng",
    featTitle: "Gom trọn các tính năng truyền nặng trong một ứng dụng",
    featSub: "Thiết kế cho file hàng chục GB, mạng Wi-Fi chập chờn, nhiều hệ điều hành khác nhau và nhu cầu trao đổi hằng ngày.",
    f1t: "Tự tìm máy & ghép đôi một lần",
    f1p: "Các máy tính và điện thoại chạy Teleport tự hiện trên radar, hoặc kết nối bằng IP. So khớp mã 6 số một lần duy nhất; từ sau đó chứng chỉ TLS 1.3 hai chiều tự nhận diện.",
    f2t: "File cực lớn, RAM phẳng",
    f2p: "Đọc ghi tuần tự từng khối từ đĩa sang đĩa kết hợp đa luồng TCP cho tệp lớn tới 4 TB, giữ mức RAM ổn định ngay cả trên máy cấu hình vừa phải.",
    f3t: "Nối lại hai chiều sau mất điện",
    f3p: "Cả máy gửi lẫn máy nhận đều lưu tiến độ trên đĩa. Rớt Wi-Fi, đóng ứng dụng hay mất điện khởi động lại, ứng dụng chỉ gửi tiếp đúng phần còn thiếu.",
    f4t: "Truyền thông minh phần thay đổi",
    f4p: "Khi máy nhận đã có bản cũ hoặc gần giống của tệp lớn, Smart Delta chỉ truyền các khối dữ liệu mới thay vì gửi lại toàn bộ tệp.",
    f5t: "Web LAN Hub (QR / PIN / PWA)",
    f5p: "Gửi và nhận file với mọi điện thoại hay máy tính khách ngay trên trình duyệt mà không cần cài app. Hỗ trợ mã QR/PIN 6 số, duyệt thư mục, xem ảnh/video và nhắn tin.",
    f6t: "Nhắn tin trực tiếp & bong bóng nổi",
    f6p: "Nhắn tin mã hóa có lịch sử lưu cục bộ, xếp hàng khi ngoại tuyến, dán ảnh chụp màn hình (Ctrl+V), khay xếp chờ file/thư mục và bong bóng kéo-thả luôn nổi.",
    f7t: "Tự phân loại & cổng đẩy tự động",
    f7p: "Tự sắp xếp file nhận vào thư mục đích theo loại tệp hoặc máy gửi; đặt file vào thư mục theo dõi để tự động đẩy sang thiết bị đã chọn.",
    f8t: "Kiểm tra toàn vẹn & biên lai ký số",
    f8p: "Kiểm tra SHA-256 từng khối và cây Merkle toàn tệp. Mỗi lượt hoàn tất đều có biên lai ký số ECDSA P-256 để kiểm chứng lại ngoại tuyến, không bao giờ ghi đè file cũ.",
    f9t: "Đồng bộ clipboard & dòng lệnh",
    f9p: "Chép chữ hoặc ảnh ở máy này để dán sang máy kia (mặc định tắt, bật riêng từng máy, lịch sử chỉ lưu trong RAM), đi kèm bộ lệnh <code>teleport</code> cho kịch bản tự động.",
    proof1: "Đo thực tế gửi 10 GiB qua Wi-Fi giữa hai máy Windows thật: RAM mỗi bên chỉ tăng khoảng 5–6 MiB. Toàn bộ số đo và cách đo công khai tại <a href=\"https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/blob/main/docs/technical/benchmark.md\">docs/technical/benchmark.md</a>.",
    proof2: "Đo thực tế Smart Delta giữa PC Windows 11 ↔ Android 15 qua Wi-Fi (tệp 32 MiB sửa 2 MiB: 3,12 giây so với 26,31 giây, khớp SHA-256 100%). Chi tiết tại <a href=\"https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/blob/main/docs/technical/benchmark.md\">benchmark.md</a>.",
    deltaFast: "Smart Delta",
    deltaSlow: "Gửi toàn bộ",
    howTitle: "Ba bước, không cần gõ IP",
    howSub: "Cài ZCL Teleport trên máy tính hoặc điện thoại Android cùng mạng Wi-Fi/LAN — hoặc mở Chia sẻ qua trình duyệt để quét mã QR từ bất kỳ thiết bị nào không cần cài app.",
    s1t: "Mở ZCL Teleport",
    s1p: "Máy tính và điện thoại Android đang mở Teleport ở gần bạn sẽ hiện lên trên radar sau vài giây.",
    s2t: "Ghép đôi một lần",
    s2p: "Hai màn hình cùng hiện mã 6 số như <button type=\"button\" class=\"code6\" title=\"Bấm để thử tạo mã 6 số mới\">482 913</button>. Xác nhận trùng khớp một lần, những lần sau hai thiết bị tự nhận ra nhau.",
    s3t: "Thả file, nhắn tin hoặc quét QR",
    s3p: "Kéo thả tệp/thư mục lên thiết bị đích, dán ảnh chụp màn hình hoặc mở Chia sẻ qua trình duyệt cho máy khách.",
    dlTitle: "Tải về",
    dlSub: "Bản máy tính v1.18.1, Android v2.6.1 và iOS v1.2.0 đã sẵn sàng kèm tệp kiểm tra toàn vẹn trên GitHub Releases, Microsoft Store và AltStore.",
    dlTagDesktop: "Máy tính · v1.18.1",
    osRec: "Phù hợp với máy của bạn",
    dlDesktopHead: "Windows, macOS & Linux",
    dlDesktopSub: "Đủ bộ cài trực tiếp, bản nén chạy ngay, công cụ dòng lệnh và SHA256SUMS.txt. Bấm vào tên gói để sao chép nhanh.",
    dlWin: "<b>Windows 10 (22H2) &amp; 11, 64-bit</b>Cài nhanh từ Microsoft Store, chạy bộ cài <code>teleport-setup-1.18.1-x64.exe</code> (tự tạo quy tắc tường lửa), giải nén bản chạy ngay <code>teleport-gui-1.18.1-windows-x64.zip</code> hoặc dùng dòng lệnh <code>teleport-cli-1.18.1-windows-x64.zip</code>.",
    dlMac: "<b>macOS 12+</b>Tải gói <code>Teleport-1.18.1-macOS.dmg</code> rồi kéo ZCL Teleport vào thư mục Applications.",
    dlLinux: "<b>Linux (x86_64)</b>Chạy trực tiếp gói độc lập <code>Teleport-1.18.1-x86_64.AppImage</code> không cần cài phức tạp.",
    dlBtnDesktop: "Tải bản máy tính",
    dlBtnStore: "Microsoft Store",
    dlTagAndroid: "Android · v2.6.1",
    dlAndroidHead: "Android 10+ (API 29+)",
    dlAndroidSub: "Tệp APK đã ký số, hỗ trợ Smart Delta, quét QR, clipboard hai chiều và tương thích trọn vẹn với bản máy tính.",
    dlApk: "<b>Tệp APK phát hành đã ký</b>Tải <code>zcl-teleport-android-2.6.1.apk</code> và đối chiếu mã băm bằng <code>SHA256SUMS.txt</code>.",
    dlBtnAndroid: "Tải APK Android",
    dlBtnAll: "Tất cả bản phát hành",
    dlTagIos: "iOS · v1.2.0",
    dlIosHead: "iOS 16+ (AltStore / SideStore)",
    dlIosSub: "Tệp IPA chưa ký cài qua AltStore / SideStore, hỗ trợ Share Extension, quét QR, clipboard hai chiều và liên thông trọn vẹn với máy tính/Android.",
    dlIpa: "<b>Nguồn AltStore / SideStore &amp; tệp IPA</b>Thêm nguồn <code>https://nha-cong-dong.github.io/zero-cloud-lan-teleport/altstore-source.json</code> hoặc tải <code>zcl-teleport-ios-1.2.0-unsigned.ipa</code> và đối chiếu <code>SHA256SUMS.txt</code>.",
    dlBtnAltstore: "Nguồn AltStore",
    dlBtnIos: "Bản phát hành iOS (.ipa)",
    osWin: "Store · .exe · .zip · CLI",
    osMac: "Có sẵn .dmg (v1.18.1)",
    osLinux: "Có sẵn AppImage (v1.18.1)",
    osAndroid: "APK đã ký (v2.6.1)",
    osIos: "AltStore · .ipa (v1.2.0)",
    dlNote: "Nếu tải bộ cài <code>.exe</code> rời từ GitHub, Windows có thể hiện cảnh báo SmartScreen do bộ cài chưa ký mã: bấm <b>More info</b> → <b>Run anyway</b>, hoặc cài trực tiếp qua <b>Microsoft Store</b>. Lần đầu chạy, hãy cho phép Teleport trên mạng <b>Private</b> khi tường lửa hỏi và đối chiếu <code>SHA256SUMS.txt</code>.",
    faqTitle: "Hỏi đáp",
    q1: "Có cần Internet không?",
    a1: "Không. Chỉ cần các thiết bị cùng một mạng Wi-Fi hoặc LAN dây. Rút dây Internet của router thì việc gửi file, nhắn tin và chia sẻ qua trình duyệt vẫn hoạt động bình thường.",
    q2: "Dữ liệu của tôi có đi đâu không?",
    a2: "Không. Tệp tin, tin nhắn và clipboard chỉ đi trực tiếp giữa các thiết bị đã ghép đôi qua lớp mã hóa TLS 1.3. Ứng dụng không có tài khoản, không có máy chủ đám mây và không thu thập thống kê sử dụng.",
    q3: "Có giới hạn dung lượng file không?",
    a3: "Mỗi tệp tối đa 4 TB, ngoài ra chỉ giới hạn bởi dung lượng trống của ổ nhận. Lưu ý ổ USB cũ định dạng FAT32 chỉ chứa được tệp nhỏ hơn 4 GB.",
    q4: "Cùng Wi-Fi mà các thiết bị không thấy nhau?",
    a4: "Wi-Fi công cộng ở quán cà phê, khách sạn hay văn phòng thường bật cô lập thiết bị. Hãy kiểm tra tường lửa đã cho phép Teleport trên mạng Private, thử nhập IP thủ công của máy kia hoặc phát điểm phát sóng từ điện thoại cho hai thiết bị cùng vào.",
    q5: "Có phải cài trên cả hai thiết bị không?",
    a5: "Không bắt buộc. Với điện thoại, máy tính bảng hoặc máy khách chưa cài Teleport, chỉ cần mở mục Chia sẻ qua trình duyệt trên máy chính rồi quét mã QR hoặc nhập mã PIN 6 số ngay trên trình duyệt web. Khi cài ứng dụng trên cả hai máy, bạn sẽ có thêm tốc độ đa luồng tối đa, nối tiếp sau mất điện hai chiều, Smart Delta và đồng bộ clipboard.",
    q6: "ZCL Teleport mạnh nhất ở điểm nào khi gửi file nặng?",
    a6: "ZCL Teleport được thiết kế riêng cho tệp cực lớn và đường truyền không ổn định: cả hai phía đều lưu trạng thái trên đĩa để nối lại sau khi rớt Wi-Fi hoặc mất điện, Smart Delta bỏ qua các phần dữ liệu chưa đổi, toàn bộ dữ liệu được kiểm chứng bằng SHA-256, cây Merkle và biên lai ký số ECDSA P-256, cùng cơ chế xác thực chứng chỉ TLS 1.3 hai chiều.",
    foot1: "Zero-Cloud LAN Teleport là phần mềm tự do theo giấy phép GPL-3.0-or-later, tác giả Nguyễn Hoàng Tùng (@tungkernel) · Nha-Cong-Dong.",
    foot2: "Trang này không dùng cookie, không theo dõi và không tải bất kỳ tài nguyên nào từ bên thứ ba.",
    footNav: "Liên kết",
    fRel: "Bản phát hành",
    fGuide: "Hướng dẫn sử dụng",
    fSec: "Bảo mật",
    fBug: "Báo lỗi",
    backTop: "Về đầu trang"
  };

  var EN = {
    demoPlay: "Resume"
  };
  var i18nNodes = document.querySelectorAll("[data-i18n],[data-i18n-html],[data-i18n-attr]");
  i18nNodes.forEach(function (el) {
    if (el.dataset.i18n) EN[el.dataset.i18n] = el.textContent;
    if (el.dataset.i18nHtml) EN[el.dataset.i18nHtml] = el.innerHTML;
    if (el.dataset.i18nAttr) {
      var p = el.dataset.i18nAttr.split(":");
      EN[p[1]] = el.getAttribute(p[0]);
    }
  });

  var META = {
    en: {
      title: document.title,
      desc: document.querySelector('meta[name="description"]').getAttribute("content"),
      ogTitle: document.querySelector('meta[property="og:title"]').getAttribute("content"),
      ogDesc: document.querySelector('meta[property="og:description"]').getAttribute("content"),
      guideHref: "https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport#using-the-app",
      barLabel: "ZCL Teleport · Desktop v1.18.1",
      senderName: "Alex-Laptop",
      receiverName: "Office-PC",
      fileName: "product-demo-4k.mkv",
      fileMeta: "18.0 GB · to Office-PC",
      copied: "Copied to clipboard: "
    },
    vi: {
      title: "ZCL Teleport — Gửi file lớn trong mạng LAN, không qua cloud",
      desc: "ZCL Teleport gửi file hàng chục GB, nhắn tin trực tiếp và đồng bộ clipboard giữa Windows, macOS, Linux, Android và trình duyệt trong cùng mạng Wi-Fi/LAN. Không cloud, không tài khoản, tự nối tiếp sau mất điện. Mã nguồn mở GPL-3.0-or-later.",
      ogTitle: "ZCL Teleport — Gửi file lớn trong mạng LAN, không qua cloud",
      ogDesc: "Chuyển file hàng chục GB, nhắn tin, Smart Delta và chia sẻ qua mã QR giữa máy tính và điện thoại trong cùng mạng LAN. Không cloud, không tài khoản.",
      guideHref: "https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/blob/main/docs/product/huong_dan_su_dung.md",
      barLabel: "ZCL Teleport · Máy tính v1.18.1",
      senderName: "Laptop-Minh",
      receiverName: "PC-Nha",
      fileName: "video-dam-cuoi.mp4",
      fileMeta: "18,0 GB · gửi tới PC-Nha",
      copied: "Đã sao chép: "
    }
  };

  var INTRO_STEPS = {
    en: [
      "Discovering LAN peer…",
      "TLS 1.3 mutual link · Direct LAN",
      "Ready · Zero Cloud"
    ],
    vi: [
      "Đang tìm thiết bị trong LAN…",
      "Kết nối TLS 1.3 trực tiếp · Nội bộ",
      "Sẵn sàng · Không qua cloud"
    ]
  };

  var reduceMotion = Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var currentLang = "en";
  var currentScreenIdx = 0;
  var currentPhase = reduceMotion ? 3 : 0;
  var motionPaused = reduceMotion;
  var demoTimer = null;

  /* Element refs */
  var headerEl = document.getElementById("topHeader");
  var scrollProg = document.getElementById("scrollProgress");
  var primaryNav = document.querySelector(".primary-nav");
  var navLinks = Array.prototype.slice.call(document.querySelectorAll(".primary-nav a"));
  var navIndicator = document.getElementById("navIndicator");
  var langBtn = document.getElementById("lang");
  var menuBtn = document.getElementById("menuBtn");
  var menuIcon = document.getElementById("menuIcon");
  var mobileNav = document.getElementById("mobileNav");
  var guideLink = document.getElementById("guideLink");

  var sceneEl = document.getElementById("heroScene");
  var demoToggleBtn = document.getElementById("demoToggle");
  var demoToggleIcon = document.getElementById("demoToggleIcon");
  var demoToggleLabel = document.getElementById("demoToggleLabel");
  var demoSender = document.getElementById("demoSender");
  var demoReceiver = document.getElementById("demoReceiver");
  var demoFile = document.getElementById("demoFile");
  var demoMeta = document.getElementById("demoMeta");
  var demoBar = document.getElementById("demoBar");
  var demoFill = document.getElementById("demoFill");
  var demoBeam = document.getElementById("demoBeam");
  var demoStatus = document.getElementById("demoStatus");
  var demoBadge = document.getElementById("demoBadge");
  var demoSpeed = document.getElementById("demoSpeed");
  var sparkLine = document.getElementById("sparkLine");
  var sparkArea = document.getElementById("sparkArea");
  var phaseBtns = Array.prototype.slice.call(document.querySelectorAll(".phase-btn"));

  var tabsWrap = document.querySelector(".tabs");
  var tabIndicator = document.getElementById("tabIndicator");
  var tabButtons = Array.prototype.slice.call(document.querySelectorAll(".tab-btn"));
  var screenImg = document.getElementById("screenImg");
  var screenPanel = document.getElementById("screenPanel");
  var screenBarLabel = document.getElementById("screenBarLabel");
  var zoomBtn = document.getElementById("zoomBtn");
  var lightbox = document.getElementById("lightbox");
  var lbImg = document.getElementById("lbImg");
  var lbTitle = document.getElementById("lbTitle");
  var lbPrev = document.getElementById("lbPrev");
  var lbNext = document.getElementById("lbNext");
  var lbClose = document.getElementById("lbClose");

  var backTopBtn = document.getElementById("backTop");
  var backTopRing = document.getElementById("backTopRing");
  var toastEl = document.getElementById("toast");
  var toastTimer = null;

  /* ===================== Toast ===================== */
  function showToast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.remove("show");
    }, 2200);
  }

  /* ===================== Typewriter Telemetry Helper ===================== */
  var eyebrowTextEl = document.querySelector('.eyebrow [data-i18n="eyebrow"]');

  function typeText(el, text, opts) {
    if (!el) return;
    opts = opts || {};
    if (el._typeTimer) { clearTimeout(el._typeTimer); el._typeTimer = null; }
    if (el._caretTimer) { clearTimeout(el._caretTimer); el._caretTimer = null; }
    el.classList.remove("type-active", "type-idle");

    if (reduceMotion || opts.instant) {
      el.textContent = text;
      if (opts.keepCaret && !reduceMotion) el.classList.add("type-idle");
      return;
    }

    var speed = opts.speed || 18;
    var delay = opts.delay || 0;
    var pos = 0;
    el.textContent = "";
    el.classList.add("type-active");

    function step() {
      pos += 1;
      el.textContent = text.slice(0, pos);
      if (pos < text.length) {
        var ch = text.charAt(pos - 1);
        var pause = (ch === "·" || ch === "—") ? speed * 2.4 : speed;
        el._typeTimer = setTimeout(step, pause);
      } else {
        el._typeTimer = null;
        el.classList.remove("type-active");
        if (opts.keepCaret) {
          el.classList.add("type-idle");
        } else if (opts.lingering !== 0) {
          el.classList.add("type-idle");
          el._caretTimer = setTimeout(function () {
            el.classList.remove("type-idle");
            el._caretTimer = null;
          }, opts.lingering || 1050);
        }
      }
    }

    el._typeTimer = setTimeout(step, delay);
  }

  /* ===================== Hero Demo Cockpit ===================== */
  function renderDemo() {
    var phase = DEMO_PHASES[currentLang][currentPhase];
    demoFill.style.width = phase.pct + "%";
    demoBar.classList.toggle("warn", phase.warn);
    demoBeam.classList.toggle("paused", phase.paused || motionPaused);
    sceneEl.classList.toggle("is-warn", phase.warn);
    sceneEl.classList.toggle("is-done", phase.done);
    sceneEl.classList.toggle("is-paused", motionPaused);
    typeText(demoStatus, phase.status, {
      speed: 26,
      keepCaret: true,
      instant: motionPaused
    });
    demoBadge.textContent = phase.badge;
    demoBadge.classList.toggle("warn", phase.warn);
    demoSpeed.textContent = phase.speed;
    if (sparkLine && sparkArea) {
      sparkLine.setAttribute("d", phase.spark);
      sparkArea.setAttribute("d", phase.spark + " L118,24 L0,24 Z");
    }
    phaseBtns.forEach(function (btn, idx) {
      btn.setAttribute("aria-pressed", idx === currentPhase ? "true" : "false");
    });
    syncMotionToggleUI();
  }

  function syncMotionToggleUI() {
    var d = currentLang === "vi" ? VI : EN;
    demoToggleLabel.textContent = motionPaused ? d.demoPlay : d.demoPause;
    demoToggleIcon.setAttribute("href", motionPaused ? "#i-play" : "#i-pause");
    demoToggleBtn.setAttribute("aria-pressed", motionPaused ? "true" : "false");
  }

  function startDemoTimer() {
    clearInterval(demoTimer);
    if (motionPaused || reduceMotion) return;
    demoTimer = setInterval(function () {
      currentPhase = (currentPhase + 1) % 4;
      renderDemo();
    }, 3800);
  }

  phaseBtns.forEach(function (btn, idx) {
    btn.addEventListener("click", function () {
      currentPhase = idx;
      renderDemo();
      startDemoTimer();
    });
  });

  demoToggleBtn.addEventListener("click", function () {
    motionPaused = !motionPaused;
    renderDemo();
    if (motionPaused) {
      clearInterval(demoTimer);
    } else {
      startDemoTimer();
    }
  });

  /* ===================== Showcase Tabs + Preload + Lightbox ===================== */
  function positionTabIndicator() {
    if (!tabIndicator || !tabsWrap) return;
    var active = tabButtons[currentScreenIdx];
    if (!active) return;
    tabIndicator.style.width = active.offsetWidth + "px";
    tabIndicator.style.height = active.offsetHeight + "px";
    tabIndicator.style.transform = "translate3d(" + (active.offsetLeft - 5) + "px," + (active.offsetTop - 5) + "px,0)";
  }

  function preloadScreens() {
    SCREEN_ORDER.forEach(function (key) {
      var img = new Image();
      img.src = SCREENS[key][currentLang].src;
    });
  }

  function renderScreen(animate) {
    var key = SCREEN_ORDER[currentScreenIdx];
    var item = SCREENS[key][currentLang];
    var barText = META[currentLang].barLabel + " · " + tabButtons[currentScreenIdx].textContent;
    typeText(screenBarLabel, barText, {
      speed: 26,
      instant: !animate,
      lingering: 1100
    });

    if (animate && !reduceMotion) {
      screenImg.classList.add("is-switching");
      setTimeout(function () {
        screenImg.src = item.src;
        screenImg.alt = item.alt;
        screenImg.classList.remove("is-switching");
      }, 130);
    } else {
      screenImg.src = item.src;
      screenImg.alt = item.alt;
    }

    if (lightbox && lightbox.open) {
      lbImg.src = item.src;
      lbImg.alt = item.alt;
      lbTitle.textContent = tabButtons[currentScreenIdx].textContent;
    }
  }

  function selectTab(idx, animate) {
    currentScreenIdx = (idx + tabButtons.length) % tabButtons.length;
    tabButtons.forEach(function (b, i) {
      var active = i === currentScreenIdx;
      b.setAttribute("aria-selected", active ? "true" : "false");
      b.tabIndex = active ? 0 : -1;
      if (active) screenPanel.setAttribute("aria-labelledby", b.id);
    });
    positionTabIndicator();
    renderScreen(animate);
  }

  tabButtons.forEach(function (btn, idx) {
    btn.addEventListener("click", function () { selectTab(idx, true); });
    btn.addEventListener("keydown", function (e) {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        var next = (idx + (e.key === "ArrowRight" ? 1 : -1) + tabButtons.length) % tabButtons.length;
        selectTab(next, true);
        tabButtons[next].focus();
      }
    });
  });

  function openLightbox() {
    if (!lightbox || !lightbox.showModal) return;
    var key = SCREEN_ORDER[currentScreenIdx];
    var item = SCREENS[key][currentLang];
    lbImg.src = item.src;
    lbImg.alt = item.alt;
    lbTitle.textContent = tabButtons[currentScreenIdx].textContent;
    lightbox.showModal();
  }

  if (zoomBtn) zoomBtn.addEventListener("click", openLightbox);
  if (screenImg) screenImg.addEventListener("click", openLightbox);
  if (lbClose) lbClose.addEventListener("click", function () { lightbox.close(); });
  if (lbPrev) lbPrev.addEventListener("click", function () { selectTab(currentScreenIdx - 1, false); });
  if (lbNext) lbNext.addEventListener("click", function () { selectTab(currentScreenIdx + 1, false); });
  if (lightbox) {
    lightbox.addEventListener("click", function (e) {
      if (e.target === lightbox) lightbox.close();
    });
    lightbox.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") { e.preventDefault(); selectTab(currentScreenIdx - 1, false); }
      if (e.key === "ArrowRight") { e.preventDefault(); selectTab(currentScreenIdx + 1, false); }
    });
  }

  /* ===================== Kinetic Word-by-Word Text Reveal ===================== */
  function splitElementWords(el) {
    var idx = 0;
    function wrapText(text, parentFrag) {
      var parts = text.split(/(\s+)/);
      for (var i = 0; i < parts.length; i++) {
        var part = parts[i];
        if (!part) continue;
        if (/^\s+$/.test(part)) {
          parentFrag.appendChild(document.createTextNode(part));
        } else {
          var mask = document.createElement("span");
          mask.className = "w-mask";
          var inner = document.createElement("span");
          inner.className = "w-in";
          inner.style.setProperty("--wi", String(idx++));
          inner.textContent = part;
          mask.appendChild(inner);
          parentFrag.appendChild(mask);
        }
      }
    }
    var frag = document.createDocumentFragment();
    var children = Array.prototype.slice.call(el.childNodes);
    for (var c = 0; c < children.length; c++) {
      var node = children[c];
      if (node.nodeType === 3) {
        wrapText(node.nodeValue || "", frag);
      } else if (node.nodeType === 1) {
        var clone = node.cloneNode(false);
        wrapText(node.textContent || "", clone);
        frag.appendChild(clone);
      }
    }
    el.innerHTML = "";
    el.appendChild(frag);
    el.classList.add("is-split");
  }

  function prepareKineticText() {
    if (reduceMotion) return;
    var targets = document.querySelectorAll("h1, section h2[data-reveal]");
    for (var i = 0; i < targets.length; i++) {
      splitElementWords(targets[i]);
    }
  }

  /* ===================== i18n ===================== */
  function applyLang(lang) {
    currentLang = lang === "vi" ? "vi" : "en";
    var d = currentLang === "vi" ? VI : EN;
    i18nNodes.forEach(function (el) {
      if (el.dataset.i18n && d[el.dataset.i18n] != null) el.textContent = d[el.dataset.i18n];
      if (el.dataset.i18nHtml && d[el.dataset.i18nHtml] != null) el.innerHTML = d[el.dataset.i18nHtml];
      if (el.dataset.i18nAttr) {
        var p = el.dataset.i18nAttr.split(":");
        if (d[p[1]] != null) el.setAttribute(p[0], d[p[1]]);
      }
    });
    prepareKineticText();
    if (eyebrowTextEl && !document.documentElement.classList.contains("intro-active")) {
      typeText(eyebrowTextEl, eyebrowTextEl.textContent, {
        speed: 32,
        delay: 260,
        lingering: 1400
      });
    }
    var m = META[currentLang];
    document.documentElement.lang = currentLang;
    document.title = m.title;
    var desc = document.querySelector('meta[name="description"]');
    var ogT = document.querySelector('meta[property="og:title"]');
    var ogD = document.querySelector('meta[property="og:description"]');
    if (desc) desc.setAttribute("content", m.desc);
    if (ogT) ogT.setAttribute("content", m.ogTitle);
    if (ogD) ogD.setAttribute("content", m.ogDesc);
    guideLink.setAttribute("href", m.guideHref);
    demoSender.textContent = m.senderName;
    demoReceiver.textContent = m.receiverName;
    demoFile.textContent = m.fileName;
    demoMeta.textContent = m.fileMeta;
    langBtn.textContent = currentLang === "en" ? "VI" : "EN";
    langBtn.setAttribute("aria-label", currentLang === "en" ? "Chuyển sang tiếng Việt" : "Switch to English");
    menuBtn.setAttribute("aria-label", currentLang === "vi" ? "Mở trình đơn" : "Open menu");
    renderScreen(false);
    renderDemo();
    requestAnimationFrame(positionTabIndicator);
    preloadScreens();
    try { localStorage.setItem("lang", currentLang); } catch (e) {}
  }

  langBtn.addEventListener("click", function () {
    applyLang(currentLang === "en" ? "vi" : "en");
  });

  /* ===================== Mobile Menu ===================== */
  function setMenuOpen(open) {
    mobileNav.classList.toggle("open", open);
    menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
    menuIcon.setAttribute("href", open ? "#i-close" : "#i-menu");
  }
  menuBtn.addEventListener("click", function () { setMenuOpen(!mobileNav.classList.contains("open")); });
  mobileNav.querySelectorAll("a").forEach(function (a) {
    a.addEventListener("click", function () { setMenuOpen(false); });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && mobileNav.classList.contains("open")) {
      setMenuOpen(false);
      menuBtn.focus();
    }
  });

  /* ===================== Scroll Progress, Scroll-Spy & Back-to-Top ===================== */
  var activeNavLink = null;
  function moveNavIndicator(link) {
    if (!navIndicator || !link) {
      if (navIndicator) navIndicator.classList.remove("visible");
      return;
    }
    navIndicator.style.width = link.offsetWidth + "px";
    navIndicator.style.transform = "translate3d(" + link.offsetLeft + "px, -50%, 0)";
    navIndicator.classList.add("visible");
  }

  navLinks.forEach(function (link) {
    link.addEventListener("mouseenter", function () { moveNavIndicator(link); });
  });
  if (primaryNav) {
    primaryNav.addEventListener("mouseleave", function () { moveNavIndicator(activeNavLink); });
  }

  var trackedSections = ["giao-dien", "tinh-nang", "cach-dung", "tai-ve", "hoi-dap"]
    .map(function (id) { return document.getElementById(id); })
    .filter(Boolean);

  if ("IntersectionObserver" in window && trackedSections.length) {
    var navObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          var id = "#" + entry.target.id;
          activeNavLink = navLinks.find(function (a) { return a.getAttribute("href") === id; }) || null;
          navLinks.forEach(function (a) { a.classList.toggle("active", a === activeNavLink); });
          moveNavIndicator(activeNavLink);
        }
      });
    }, { rootMargin: "-30% 0px -58% 0px" });
    trackedSections.forEach(function (sec) { navObserver.observe(sec); });
  }

  var scrollTicking = false;
  var RING_CIRC = 144.5;
  function updateScroll() {
    scrollTicking = false;
    var docH = document.documentElement.scrollHeight - window.innerHeight;
    var ratio = docH > 0 ? Math.min(1, Math.max(0, window.scrollY / docH)) : 0;
    if (scrollProg) scrollProg.style.transform = "scaleX(" + ratio + ")";
    if (headerEl) headerEl.classList.toggle("scrolled", window.scrollY > 18);
    if (backTopBtn && backTopRing) {
      backTopBtn.classList.toggle("visible", ratio > 0.28);
      backTopRing.style.strokeDashoffset = String(RING_CIRC * (1 - ratio));
    }
    if (window.scrollY < 200 && activeNavLink) {
      activeNavLink = null;
      navLinks.forEach(function (a) { a.classList.remove("active"); });
      moveNavIndicator(null);
    }
    if (sweepReveals) sweepReveals();
  }
  window.addEventListener("scroll", function () {
    if (!scrollTicking) {
      scrollTicking = true;
      requestAnimationFrame(updateScroll);
    }
  }, { passive: true });
  if (backTopBtn) {
    backTopBtn.addEventListener("click", function () {
      window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
      if (window.location.hash && window.history && typeof window.history.replaceState === "function") {
        try {
          window.history.replaceState(null, "", window.location.pathname + window.location.search);
        } catch (e) {}
      }
    });
  }

  /* ===================== Spotlight Cursor Tracking ===================== */
  if (window.matchMedia && window.matchMedia("(hover: hover)").matches) {
    var spotCards = document.querySelectorAll(".spot-card");
    spotCards.forEach(function (card) {
      card.addEventListener("pointermove", function (e) {
        var rect = card.getBoundingClientRect();
        card.style.setProperty("--mx", (e.clientX - rect.left) + "px");
        card.style.setProperty("--my", (e.clientY - rect.top) + "px");
      });
    });
  }

  /* ===================== Animated Stat Counters & Smart Delta Reveal ===================== */
  var proofGrid = document.querySelector(".proof-grid");
  var deltaViz = document.getElementById("deltaViz");
  var statCounters = document.querySelectorAll("[data-count]");
  var statRafIds = [];

  function cancelStatAnims() {
    while (statRafIds.length) cancelAnimationFrame(statRafIds.pop());
  }

  function animateStats() {
    cancelStatAnims();
    if (deltaViz) deltaViz.classList.add("in-view");
    if (reduceMotion) return;

    statCounters.forEach(function (el) {
      var target = parseFloat(el.dataset.count);
      var decimals = parseInt(el.dataset.decimals || "0", 10);
      var suffix = el.dataset.suffix || "";
      var startVal = parseFloat(el.dataset.start || "0");
      var duration = 1250;
      var t0 = performance.now();

      function tick(now) {
        var p = Math.min(1, (now - t0) / duration);
        var eased = p === 1 ? 1 : 1 - Math.pow(2, -10 * p);
        var val = startVal + (target - startVal) * eased;
        el.textContent = val.toFixed(decimals) + suffix;
        if (p < 1) {
          statRafIds.push(requestAnimationFrame(tick));
        }
      }
      statRafIds.push(requestAnimationFrame(tick));
    });
  }

  if (proofGrid && "IntersectionObserver" in window && !reduceMotion) {
    var statObs = new IntersectionObserver(function (entries) {
      if (entries[0].isIntersecting) {
        animateStats();
      } else {
        cancelStatAnims();
        if (deltaViz) deltaViz.classList.remove("in-view");
      }
    }, { threshold: 0.08 });
    statObs.observe(proofGrid);
  } else {
    if (deltaViz) deltaViz.classList.add("in-view");
  }

  /* ===================== Interactive 6-Digit Pairing Code (Step 2) ===================== */
  document.addEventListener("click", function (e) {
    var btn = e.target.closest(".code6");
    if (!btn) return;
    var finalNum = String(Math.floor(100000 + Math.random() * 900000));
    var formatted = finalNum.slice(0, 3) + " " + finalNum.slice(3);
    if (reduceMotion) {
      btn.textContent = formatted;
      return;
    }
    var frames = 0;
    var iv = setInterval(function () {
      frames += 1;
      if (frames >= 7) {
        clearInterval(iv);
        btn.textContent = formatted;
      } else {
        var tmp = String(Math.floor(100000 + Math.random() * 900000));
        btn.textContent = tmp.slice(0, 3) + " " + tmp.slice(3);
      }
    }, 34);
  });

  /* ===================== OS Auto-Detection & Click-to-Copy ===================== */
  function detectOS() {
    var ua = (navigator.userAgent || "").toLowerCase();
    var plat = (navigator.userAgentData && navigator.userAgentData.platform || navigator.platform || "").toLowerCase();
    if (/android/.test(ua)) return "android";
    if (/iphone|ipad|ipod/.test(ua) || (/mac/.test(plat) && navigator.maxTouchPoints > 1)) return "ios";
    if (/win/.test(plat) || /windows/.test(ua)) return "windows";
    if (/mac/.test(plat) || /macintosh/.test(ua)) return "macos";
    if (/linux/.test(plat) || /linux/.test(ua)) return "linux";
    return null;
  }

  var detectedOS = detectOS();
  if (detectedOS) {
    var cardId = detectedOS === "android" ? "cardAndroid" : (detectedOS === "ios" ? "cardIos" : "cardDesktop");
    var badgeId = detectedOS === "android" ? "badgeAndroid" : (detectedOS === "ios" ? "badgeIos" : "badgeDesktop");
    var targetCard = document.getElementById(cardId);
    var targetBadge = document.getElementById(badgeId);
    if (targetCard) targetCard.classList.add("os-recommended");
    if (targetBadge) targetBadge.classList.add("show");
    document.querySelectorAll('[data-os="' + detectedOS + '"]').forEach(function (el) {
      el.classList.add("os-match");
    });
  }

  document.addEventListener("click", function (e) {
    var codeEl = e.target.closest(".pkg-list code");
    if (!codeEl) return;
    var text = codeEl.textContent.trim();
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        showToast(META[currentLang].copied + text);
      }).catch(function () {});
    }
  });

  /* Clear sticky text selection when clicking non-selectable areas */
  var SELECTABLE_SELECTOR = 'code, pre, kbd, .faq-body, .note, input, textarea, [contenteditable="true"]';
  document.addEventListener("pointerdown", function (e) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    var sel = window.getSelection && window.getSelection();
    if (!sel || sel.isCollapsed) return;
    var target = e.target && e.target.nodeType === 1 ? e.target : (e.target && e.target.parentElement);
    var inSelectable = target && target.closest(SELECTABLE_SELECTOR) && !target.closest(".delta-viz");
    if (!inSelectable) {
      sel.removeAllRanges();
    }
  });

  /* ===================== Smooth FAQ Accordion ===================== */
  document.querySelectorAll(".faq details").forEach(function (det) {
    var summary = det.querySelector("summary");
    var body = det.querySelector(".faq-body");
    if (!summary || !body || !body.animate) return;
    var anim = null;

    summary.addEventListener("click", function (e) {
      if (reduceMotion) return;
      e.preventDefault();
      if (anim) anim.cancel();

      if (!det.open) {
        det.open = true;
        var fullH = body.scrollHeight;
        anim = body.animate(
          [{ height: "0px", opacity: 0 }, { height: fullH + "px", opacity: 1 }],
          { duration: 260, easing: "cubic-bezier(0.22, 1, 0.36, 1)" }
        );
        anim.onfinish = function () { anim = null; };
      } else {
        var curH = body.scrollHeight;
        anim = body.animate(
          [{ height: curH + "px", opacity: 1 }, { height: "0px", opacity: 0 }],
          { duration: 210, easing: "cubic-bezier(0.22, 1, 0.36, 1)" }
        );
        anim.onfinish = function () {
          det.open = false;
          anim = null;
        };
      }
    });
  });

  /* ===================== Hero Canvas 2D LAN Mesh ===================== */
  var resetHeroCanvasBoot = null;
  (function initHeroCanvas() {
    var canvas = document.getElementById("heroCanvas");
    var heroEl = document.getElementById("top");
    if (!canvas || !heroEl) return;
    var ctx = canvas.getContext("2d");
    if (!ctx) return;

    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var width = 0;
    var height = 0;
    var nodes = [];
    var pulses = [];
    var pointer = { x: -999, y: -999, active: false };
    var inView = true;
    var rafId = null;
    var bootStart = performance.now();
    var boostDuration = 4200;
    resetHeroCanvasBoot = function () {
      bootStart = performance.now();
    };

    function buildNodes() {
      var count = width < 700 ? 14 : 24;
      nodes = [];
      for (var i = 0; i < count; i++) {
        nodes.push({
          x: Math.random() * width,
          y: Math.random() * height,
          vx: (Math.random() - 0.5) * 0.28,
          vy: (Math.random() - 0.5) * 0.24,
          r: 2 + Math.random() * 1.6
        });
      }
      pulses = [];
    }

    function resize() {
      var rect = heroEl.getBoundingClientRect();
      width = Math.max(320, Math.floor(rect.width));
      height = Math.max(320, Math.floor(rect.height));
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      buildNodes();
      if (reduceMotion) drawFrame(true);
    }

    function drawFrame(isStatic) {
      ctx.clearRect(0, 0, width, height);
      var mintRGB = "61, 217, 165";
      var lineRGB = "180, 198, 220";
      var maxDist = width < 700 ? 150 : 210;
      var elapsed = performance.now() - bootStart;
      var boost = (!isStatic && !reduceMotion && elapsed < boostDuration)
        ? Math.pow(1 - elapsed / boostDuration, 2)
        : 0;
      var speedMul = 1 + boost * 2.0;

      /* Opening canvas sonar shockwave radiating from Hero cockpit */
      if (!isStatic && !reduceMotion && elapsed < 2800) {
        var sp = elapsed / 2800;
        var easedSp = 1 - Math.pow(1 - sp, 3);
        var cx = width > 980 ? width * 0.72 : width * 0.5;
        var cy = width > 980 ? height * 0.5 : height * 0.68;
        var rad = 36 + easedSp * Math.max(width, height) * 0.62;
        ctx.strokeStyle = "rgba(" + mintRGB + "," + ((1 - sp) * 0.30).toFixed(3) + ")";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.arc(cx, cy, rad, 0, Math.PI * 2);
        ctx.stroke();
      }

      if (!isStatic && !motionPaused) {
        for (var i = 0; i < nodes.length; i++) {
          var n = nodes[i];
          n.x += n.vx * speedMul;
          n.y += n.vy * speedMul;
          if (n.x < 12 || n.x > width - 12) n.vx *= -1;
          if (n.y < 12 || n.y > height - 12) n.vy *= -1;
          if (pointer.active) {
            var dxp = pointer.x - n.x;
            var dyp = pointer.y - n.y;
            var dp = Math.hypot(dxp, dyp);
            if (dp > 24 && dp < 160) {
              n.x += (dxp / dp) * 0.16;
              n.y += (dyp / dp) * 0.16;
            }
          }
        }
      }

      /* Edges */
      for (var a = 0; a < nodes.length; a++) {
        for (var b = a + 1; b < nodes.length; b++) {
          var dx = nodes[a].x - nodes[b].x;
          var dy = nodes[a].y - nodes[b].y;
          var dist = Math.hypot(dx, dy);
          if (dist < maxDist) {
            var alpha = (1 - dist / maxDist) * (0.13 + boost * 0.14);
            ctx.strokeStyle = "rgba(" + (boost > 0.25 ? mintRGB : lineRGB) + "," + alpha.toFixed(3) + ")";
            ctx.lineWidth = 1 + boost * 0.5;
            ctx.beginPath();
            ctx.moveTo(nodes[a].x, nodes[a].y);
            ctx.lineTo(nodes[b].x, nodes[b].y);
            ctx.stroke();

            var maxPulses = boost > 0.1 ? 18 : 7;
            var spawnChance = boost > 0.1 ? 0.025 : 0.0025;
            if (!isStatic && !motionPaused && pulses.length < maxPulses && Math.random() < spawnChance) {
              pulses.push({ a: a, b: b, t: 0, speed: (0.008 + Math.random() * 0.007) * (1 + boost * 1.2) });
            }
          }
        }
      }

      /* Pulses */
      for (var p = pulses.length - 1; p >= 0; p--) {
        var pl = pulses[p];
        if (!isStatic && !motionPaused) pl.t += pl.speed;
        if (pl.t >= 1) {
          pulses.splice(p, 1);
          continue;
        }
        var na = nodes[pl.a];
        var nb = nodes[pl.b];
        var px = na.x + (nb.x - na.x) * pl.t;
        var py = na.y + (nb.y - na.y) * pl.t;
        ctx.fillStyle = "rgba(" + mintRGB + ",0.85)";
        ctx.beginPath();
        ctx.arc(px, py, 2.8, 0, Math.PI * 2);
        ctx.fill();
      }

      /* Nodes */
      for (var k = 0; k < nodes.length; k++) {
        var nd = nodes[k];
        ctx.fillStyle = k % 3 === 0
          ? "rgba(" + mintRGB + ",0.58)"
          : "rgba(" + lineRGB + ",0.24)";
        ctx.beginPath();
        ctx.arc(nd.x, nd.y, nd.r, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    function loop() {
      rafId = null;
      if (!inView || document.hidden || reduceMotion) return;
      drawFrame(false);
      rafId = requestAnimationFrame(loop);
    }

    function ensureRunning() {
      if (!rafId && inView && !document.hidden && !reduceMotion) {
        rafId = requestAnimationFrame(loop);
      }
    }

    heroEl.addEventListener("pointermove", function (e) {
      var rect = heroEl.getBoundingClientRect();
      pointer.x = e.clientX - rect.left;
      pointer.y = e.clientY - rect.top;
      pointer.active = true;
    });
    heroEl.addEventListener("pointerleave", function () { pointer.active = false; });

    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) ensureRunning();
    });

    if ("IntersectionObserver" in window) {
      var heroObs = new IntersectionObserver(function (entries) {
        inView = entries[0].isIntersecting;
        if (inView) ensureRunning();
      }, { threshold: 0.05 });
      heroObs.observe(heroEl);
    }

    window.addEventListener("resize", function () {
      resize();
      positionTabIndicator();
      if (activeNavLink) moveNavIndicator(activeNavLink);
    });

    resize();
    ensureRunning();
  })();

  /* ===================== Bidirectional Scroll-Triggered Reveal ===================== */
  var sweepReveals = null;
  (function initScrollReveal() {
    var revealEls = Array.prototype.slice.call(document.querySelectorAll("[data-reveal]"));
    if (!revealEls.length || reduceMotion || !("IntersectionObserver" in window)) return;

    /* Assign stagger delays to children inside [data-reveal-stagger] groups */
    document.querySelectorAll("[data-reveal-stagger]").forEach(function (group) {
      var step = parseInt(group.getAttribute("data-reveal-stagger") || "95", 10);
      var children = group.querySelectorAll(":scope > [data-reveal]");
      children.forEach(function (child, idx) {
        if (!child.hasAttribute("data-reveal-delay")) {
          child.style.setProperty("--reveal-delay", Math.min(idx * step, 620) + "ms");
        }
      });
    });

    /* Apply explicit per-element delays */
    revealEls.forEach(function (el) {
      var explicit = el.getAttribute("data-reveal-delay");
      if (explicit) el.style.setProperty("--reveal-delay", explicit + "ms");
    });

    document.documentElement.classList.add("has-reveal");

    var revealObs = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var el = entry.target;
        if (entry.isIntersecting) {
          el.classList.add("is-revealed");
          el.classList.remove("is-above");
        } else {
          el.classList.remove("is-revealed");
          el.classList.toggle("is-above", entry.boundingClientRect.top < 0);
        }
      });
    }, { threshold: 0.02, rootMargin: "0px 0px -3% 0px" });

    /* Bidirectional rAF sweep with hysteresis so fast drags/jumps never leave elements stuck */
    sweepReveals = function () {
      var vh = window.innerHeight || document.documentElement.clientHeight;
      var enterBottom = vh * 0.96;
      var enterTop = vh * 0.04;
      for (var i = 0; i < revealEls.length; i++) {
        var el = revealEls[i];
        var r = el.getBoundingClientRect();
        if (r.top < enterBottom && r.bottom > enterTop) {
          el.classList.add("is-revealed");
          el.classList.remove("is-above");
        } else if (r.bottom <= 0) {
          el.classList.remove("is-revealed");
          el.classList.add("is-above");
        } else if (r.top >= vh) {
          el.classList.remove("is-revealed");
          el.classList.remove("is-above");
        }
      }
    };

    revealEls.forEach(function (el) {
      revealObs.observe(el);
    });
    sweepReveals();
  })();

  /* ===================== Boot ===================== */
  var start = new URLSearchParams(location.search).get("lang");
  if (!start) { try { start = localStorage.getItem("lang"); } catch (e) {} }
  if (!start) start = /^vi\b/i.test(navigator.language || "") ? "vi" : "en";
  applyLang(start);
  updateScroll();

  /* ===================== 3-Second Opening Telemetry Ignition ===================== */
  function runOpeningIgnition(fromIntro) {
    if (resetHeroCanvasBoot) resetHeroCanvasBoot();
    if (fromIntro && eyebrowTextEl && !reduceMotion) {
      typeText(eyebrowTextEl, eyebrowTextEl.textContent, {
        speed: 32,
        delay: 260,
        lingering: 1400
      });
    }
    if (reduceMotion || !sceneEl) {
      if (!reduceMotion) startDemoTimer();
      return;
    }
    sceneEl.classList.add("is-igniting");

    /* Brief 0 -> 94 MB/s speed surge while the cockpit boots */
    if (demoSpeed) {
      var targetSpeed = 94;
      var t0 = performance.now() + 560;
      var dur = 1650;
      function tickSpeed(now) {
        if (currentPhase !== 0 || motionPaused) return;
        if (now < t0) {
          demoSpeed.textContent = "0 MB/s";
          requestAnimationFrame(tickSpeed);
          return;
        }
        var p = Math.min(1, (now - t0) / dur);
        var eased = 1 - Math.pow(1 - p, 3);
        demoSpeed.textContent = Math.round(targetSpeed * eased) + " MB/s";
        if (p < 1) requestAnimationFrame(tickSpeed);
      }
      requestAnimationFrame(tickSpeed);
    }

    setTimeout(function () {
      sceneEl.classList.remove("is-igniting");
    }, 3800);

    setTimeout(function () {
      if (!motionPaused) startDemoTimer();
    }, 2400);
  }

  /* ===================== Opening Intro Scene ===================== */
  (function initIntroScene() {
    var root = document.documentElement;
    var introEl = document.getElementById("introScene");
    var statusEl = document.getElementById("introStatusText");
    if (!introEl || reduceMotion || !root.classList.contains("intro-active")) {
      root.classList.remove("intro-active", "intro-leaving");
      if (introEl) introEl.hidden = true;
      runOpeningIgnition(false);
      return;
    }

    var steps = INTRO_STEPS[currentLang] || INTRO_STEPS.en;
    var timers = [];
    var finished = false;

    function setStep(idx) {
      if (!statusEl || !steps[idx]) return;
      statusEl.classList.add("is-swapping");
      timers.push(setTimeout(function () {
        statusEl.textContent = steps[idx];
        statusEl.classList.remove("is-swapping");
      }, 170));
    }

    if (statusEl) statusEl.textContent = steps[0];
    timers.push(setTimeout(function () { setStep(1); }, 920));
    timers.push(setTimeout(function () { setStep(2); }, 1820));

    function finishIntro() {
      if (finished) return;
      finished = true;
      for (var i = 0; i < timers.length; i++) clearTimeout(timers[i]);
      root.classList.remove("intro-active");
      root.classList.add("intro-leaving");
      runOpeningIgnition(true);
      setTimeout(function () {
        root.classList.remove("intro-leaving");
        introEl.hidden = true;
      }, 760);
    }

    timers.push(setTimeout(finishIntro, 2550));
  })();
})();
