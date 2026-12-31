cask "zcl-teleport" do
  version "1.16.1"
  sha256 "eada5dd7ce97bc301c7d616eeca10fde0130c92bcd80ec6df2b19284979b1b08"

  url "https://github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/releases/download/v#{version}/Teleport-#{version}-macOS.dmg",
      verified: "github.com/Nha-Cong-Dong/zero-cloud-lan-teleport/"
  name "ZCL Teleport"
  desc "Direct LAN file transfer and clipboard sync without cloud servers"
  homepage "https://tungkernel.github.io/#apps/teleport"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on macos: ">= :monterey"

  app "Teleport.app"

  zap trash: [
    "~/Library/Application Support/Teleport",
    "~/Library/Caches/Teleport",
    "~/Library/Preferences/io.github.nhacongdong.teleport.plist",
  ]

  caveats <<~EOS
    Bản phát hành macOS hiện chưa qua Apple notarization.
    Nếu macOS chặn khi mở lần đầu, bạn có thể cài kèm cờ bỏ cách ly:
      brew install --cask --no-quarantine zcl-teleport
    hoặc chạy sau khi cài:
      xattr -dr com.apple.quarantine /Applications/Teleport.app
  EOS
end
