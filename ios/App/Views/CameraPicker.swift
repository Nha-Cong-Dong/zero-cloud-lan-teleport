import SwiftUI
import UIKit

/// Chụp ảnh trực tiếp từ máy ảnh để đính kèm gửi ngay trong cuộc trò chuyện.
public struct CameraPicker: UIViewControllerRepresentable {
    public let onImageCaptured: (URL) -> Void
    @Environment(\.dismiss) private var dismiss

    public init(onImageCaptured: @escaping (URL) -> Void) {
        self.onImageCaptured = onImageCaptured
    }

    public func makeCoordinator() -> Coordinator {
        Coordinator(parent: self)
    }

    public func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = UIImagePickerController.isSourceTypeAvailable(.camera) ? .camera : .photoLibrary
        picker.delegate = context.coordinator
        return picker
    }

    public func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}

    public final class Coordinator: NSObject, UINavigationControllerDelegate, UIImagePickerControllerDelegate {
        private let parent: CameraPicker

        public init(parent: CameraPicker) {
            self.parent = parent
        }

        public func imagePickerController(
            _ picker: UIImagePickerController,
            didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]
        ) {
            if let image = info[.originalImage] as? UIImage,
               let data = image.jpegData(compressionQuality: 0.9) {
                let tmp = FileManager.default.temporaryDirectory
                    .appendingPathComponent("camera_\(Int(Date().timeIntervalSince1970)).jpg")
                if (try? data.write(to: tmp, options: .atomic)) != nil {
                    parent.onImageCaptured(tmp)
                }
            }
            parent.dismiss()
        }

        public func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            parent.dismiss()
        }
    }
}
