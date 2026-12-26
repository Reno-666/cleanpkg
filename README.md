# CleanPkg

Trình quản lý và gỡ cài đặt ứng dụng sạch, siêu nhẹ cho Linux — hỗ trợ đa nguồn (**Pacman / AUR, Flatpak, Snap, APT, DNF, AppImage & Cục bộ**), có sẵn **AppImage** chạy ngay trên mọi distro Linux hiện đại.

## Tính năng nổi bật

- **Quản lý tập trung mọi nguồn ứng dụng:** Tự động phát hiện ứng dụng cài qua `pacman`, `AUR`, `Flatpak` (cả `system` và `user`), `Snap`, `APT`, `DNF`, `AppImage` và ứng dụng cục bộ trong `~/.local/share/applications`.
- **Hiển thị icon ứng dụng thật + thông số chi tiết:** Tên hiển thị chuẩn, icon lấy từ hệ thống/Flatpak, dung lượng cài đặt, phiên bản, ngày cài đặt, cảnh báo phụ thuộc (`Required By`) và khóa bảo vệ gói cốt lõi Linux (`glibc`, `systemd`, `linux`, `pacman`, `apt`...).
- **Gỡ cài đặt sạch & minh bạch:** Xin quyền qua `pkexec` chuẩn desktop, hiển thị rõ câu lệnh thực thi + nhật ký tiến trình trực tiếp, tự động phát hiện dữ liệu/cache còn sót trong `~/.config`, `~/.cache`, `~/.local/share`, `~/.var/app` để bạn chọn dọn sạch.
- **Dọn gói thừa / mồ côi:** Kiểm tra và dọn nhanh thư viện mồ côi (`pacman -Qdtq`) cùng runtime Flatpak không còn sử dụng.
- **Giao diện Minimalism & Swiss Dark:** Thiết kế rõ ràng, độ tương phản cao, hỗ trợ phím tắt (`Ctrl+F` tìm, `F5` làm mới, `Del` gỡ cài đặt).

## Cài đặt nhanh

### Cách 1: Tải trực tiếp file **AppImage** (chạy ngay, không cần cài gì)

1. Vào trang **[GitHub Releases](https://github.com/Reno-666/cleanpkg/releases/latest)** và tải **`CleanPkg-x86_64.AppImage`**.
2. Cấp quyền chạy và mở ngay:
   ```bash
   chmod +x CleanPkg-x86_64.AppImage
   ./CleanPkg-x86_64.AppImage
   ```

### Cách 2: Cài 1 lệnh vào Menu ứng dụng + lệnh `cleanpkg` (tự động tải AppImage & gắn icon)

```bash
curl -fsSL https://raw.githubusercontent.com/Reno-666/cleanpkg/main/install.sh | bash
```

*(Hoặc cài từ mã nguồn Python siêu nhẹ trên máy đã có `PyQt6`: `curl -fsSL https://raw.githubusercontent.com/Reno-666/cleanpkg/main/install.sh | bash -s -- --source`)*

Gỡ cài đặt:

```bash
bash uninstall.sh
```

## Tự build AppImage trên máy

```bash
git clone https://github.com/Reno-666/cleanpkg.git
cd cleanpkg
bash scripts/build-appimage.sh
```

File đầu ra nằm tại `dist/CleanPkg-x86_64.AppImage` kèm mã kiểm tra `dist/SHA256SUMS.txt`.
