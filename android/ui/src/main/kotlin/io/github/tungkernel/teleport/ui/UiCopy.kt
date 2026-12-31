package io.github.tungkernel.teleport.ui

import io.github.tungkernel.teleport.app.AppSettings

/**
 * Bộ chuỗi hiển thị song ngữ Việt/Anh, cập nhật tức thời khi đổi ngôn ngữ trong Cài đặt.
 *
 * Chuỗi nào bản máy tính đã có thì chép nguyên văn từ `src/teleport/ui` (tiếng Việt) và
 * `src/teleport/ui/i18n/teleport_en.ts` (tiếng Anh) để hai bản gọi cùng một tên.
 *
 * Tách constructor nội bộ thành hai nhóm ([UiCopyBase] và [UiCopyExtra]) để luôn dưới giới hạn
 * 255 tham số constructor của JVM trong khi mọi trường `String` vẫn nằm trực tiếp trên [UiCopy].
 */
class UiCopy internal constructor(
    base: UiCopyBase,
    extra: UiCopyExtra,
) {
    val appTitle: String = base.appTitle
    val thisDeviceLabel: String = base.thisDeviceLabel
    val addressLabel: String = base.addressLabel
    val copyAddressLabel: String = base.copyAddressLabel
    val copiedAddressTemplate: String = base.copiedAddressTemplate
    val transfersActiveTemplate: String = base.transfersActiveTemplate
    val pairNewDeviceLabel: String = base.pairNewDeviceLabel
    val settingsTitle: String = base.settingsTitle
    val selectDeviceHint: String = base.selectDeviceHint
    val noDevicesTitle: String = base.noDevicesTitle
    val noDevicesHint: String = base.noDevicesHint
    val onlineLabel: String = base.onlineLabel
    val offlineLabel: String = base.offlineLabel
    val shareBannerTitle: String = base.shareBannerTitle
    val shareBannerHint: String = base.shareBannerHint
    val backLabel: String = base.backLabel
    val cancelLabel: String = base.cancelLabel
    val closeLabel: String = base.closeLabel
    val confirmLabel: String = base.confirmLabel
    val connectLabel: String = base.connectLabel
    val reconnectLabel: String = base.reconnectLabel
    val saveLabel: String = base.saveLabel
    val copyLabel: String = base.copyLabel
    val deleteMessageLabel: String = base.deleteMessageLabel
    val deletePhotoLabel: String = base.deletePhotoLabel
    val deletePhotoBatchLabel: String = base.deletePhotoBatchLabel
    val deleteFileLabel: String = base.deleteFileLabel
    val copiedMessageNotice: String = base.copiedMessageNotice
    val shareLabel: String = base.shareLabel
    val switchOn: String = base.switchOn
    val switchOff: String = base.switchOff
    val onboardingTitle: String = base.onboardingTitle
    val onboardingSubtitle: String = base.onboardingSubtitle
    val onboardingStartLabel: String = base.onboardingStartLabel
    val onboardingNotificationHint: String = base.onboardingNotificationHint
    val noWifiBanner: String = base.noWifiBanner
    val peerWaitingOfferHint: String = base.peerWaitingOfferHint
    val statusReadyLabel: String = base.statusReadyLabel
    val statusHiddenLabel: String = base.statusHiddenLabel
    val statusVisibleLabel: String = base.statusVisibleLabel
    val thisDeviceInfoTitle: String = base.thisDeviceInfoTitle
    val deviceInfoLabel: String = base.deviceInfoLabel
    val openFileLabel: String = base.openFileLabel
    val viewAllFilesTemplate: String = base.viewAllFilesTemplate
    val filesListTitle: String = base.filesListTitle
    val cannotOpenFileError: String = base.cannotOpenFileError
    val chatEmptyHint: String = base.chatEmptyHint
    val messageHint: String = base.messageHint
    val attachLabel: String = base.attachLabel
    val attachPhotosLabel: String = base.attachPhotosLabel
    val attachPhotosDesc: String = base.attachPhotosDesc
    val attachFilesLabel: String = base.attachFilesLabel
    val attachFilesDesc: String = base.attachFilesDesc
    val attachFolderLabel: String = base.attachFolderLabel
    val attachFolderDesc: String = base.attachFolderDesc
    val pasteClipboardLabel: String = base.pasteClipboardLabel
    val pasteClipboardDesc: String = base.pasteClipboardDesc
    val clipboardEmptyNotice: String = base.clipboardEmptyNotice
    val searchChatHint: String = base.searchChatHint
    val searchNoResults: String = base.searchNoResults
    val scrollToBottomLabel: String = base.scrollToBottomLabel
    val showMoreLabel: String = base.showMoreLabel
    val showLessLabel: String = base.showLessLabel
    val sendLabel: String = base.sendLabel
    val resendLabel: String = base.resendLabel
    val alwaysAcceptFromPeerLabel: String = base.alwaysAcceptFromPeerLabel
    val connectByIpLabel: String = base.connectByIpLabel
    val connectByIpHint: String = base.connectByIpHint
    val offlineComposerNotice: String = base.offlineComposerNotice
    val todayTemplate: String = base.todayTemplate
    val yesterdayTemplate: String = base.yesterdayTemplate
    val dateShortPattern: String = base.dateShortPattern
    val dateLongPattern: String = base.dateLongPattern
    val etaTemplate: String = base.etaTemplate
    val secondsTemplate: String = base.secondsTemplate
    val minutesTemplate: String = base.minutesTemplate
    val hoursTemplate: String = base.hoursTemplate
    val saveToTemplate: String = base.saveToTemplate
    val acceptLabel: String = base.acceptLabel
    val rejectLabel: String = base.rejectLabel
    val cancelTransferLabel: String = base.cancelTransferLabel
    val secureConnectionLabel: String = base.secureConnectionLabel
    val securityDetailsLabel: String = base.securityDetailsLabel
    val peerCustomSectionLabel: String = base.peerCustomSectionLabel
    val autoAcceptPeerLabel: String = base.autoAcceptPeerLabel
    val autoAcceptPeerHint: String = base.autoAcceptPeerHint
    val connectionSectionLabel: String = base.connectionSectionLabel
    val deviceIdTemplate: String = base.deviceIdTemplate
    val copyDeviceIdLabel: String = base.copyDeviceIdLabel
    val clearPeerHistoryLabel: String = base.clearPeerHistoryLabel
    val clearPeerHistoryConfirmTitle: String = base.clearPeerHistoryConfirmTitle
    val clearPeerHistoryConfirmBody: String = base.clearPeerHistoryConfirmBody
    val historyClearedNotice: String = base.historyClearedNotice
    val unpairLabel: String = base.unpairLabel
    val unpairConfirmTitle: String = base.unpairConfirmTitle
    val unpairConfirmNamedTitle: String = base.unpairConfirmNamedTitle
    val unpairConfirmBody: String = base.unpairConfirmBody
    val discoverTitle: String = base.discoverTitle
    val discoverHint: String = base.discoverHint
    val rescanLabel: String = base.rescanLabel
    val scanningLabel: String = base.scanningLabel
    val waitPairingTitle: String = base.waitPairingTitle
    val waitPairingActiveHint: String = base.waitPairingActiveHint
    val waitPairingInactiveHint: String = base.waitPairingInactiveHint
    val listViewLabel: String = base.listViewLabel
    val circleViewLabel: String = base.circleViewLabel
    val youLabel: String = base.youLabel
    val notPairedLabel: String = base.notPairedLabel
    val pairedLabel: String = base.pairedLabel
    val radarEmpty: String = base.radarEmpty
    val manualAddressButtonLabel: String = base.manualAddressButtonLabel
    val manualAddressPlaceholder: String = base.manualAddressPlaceholder
    val manualAddressHint: String = base.manualAddressHint
    val pairButtonLabel: String = base.pairButtonLabel
    val localEndpointLabel: String = base.localEndpointLabel
    val localEndpointEmpty: String = base.localEndpointEmpty
    val pairingTitle: String = base.pairingTitle
    val pairingCompareHint: String = base.pairingCompareHint
    val pairingRequestHint: String = base.pairingRequestHint
    val pairingCodeLabel: String = base.pairingCodeLabel
    val pairingPeerTemplate: String = base.pairingPeerTemplate
    val pairingKnownNameTemplate: String = base.pairingKnownNameTemplate
    val pairingRenameTemplate: String = base.pairingRenameTemplate
    val pairingCountdownTemplate: String = base.pairingCountdownTemplate
    val pairingWarningTemplate: String = base.pairingWarningTemplate
    val pairingWaitingPeer: String = base.pairingWaitingPeer
    val pairMatchLabel: String = base.pairMatchLabel
    val pairNoMatchLabel: String = base.pairNoMatchLabel
    val sectionGeneral: String = base.sectionGeneral
    val sectionAppearance: String = base.sectionAppearance
    val sectionDevicesPrivacy: String = base.sectionDevicesPrivacy
    val sectionAdvanced: String = base.sectionAdvanced
    val identityLabel: String = base.identityLabel
    val deviceNameLabel: String = base.deviceNameLabel
    val deviceNameHint: String = base.deviceNameHint
    val stealthLabel: String = base.stealthLabel
    val stealthHint: String = base.stealthHint
    val backgroundListenLabel: String = base.backgroundListenLabel
    val backgroundListenHint: String = base.backgroundListenHint
    val backgroundListenTimeoutNotice: String = base.backgroundListenTimeoutNotice
    val autoAcceptLabel: String = base.autoAcceptLabel
    val autoAcceptHint: String = base.autoAcceptHint
    val acceptTimeoutLabel: String = extra.acceptTimeoutLabel
    val acceptTimeoutHint: String = extra.acceptTimeoutHint
    val speedLimitLabel: String = extra.speedLimitLabel
    val speedLimitHint: String = extra.speedLimitHint
    val speedUnlimited: String = extra.speedUnlimited
    val subfolderPerTransferLabel: String = extra.subfolderPerTransferLabel
    val subfolderPerTransferHint: String = extra.subfolderPerTransferHint
    val tempRetentionLabel: String = extra.tempRetentionLabel
    val tempRetentionHint: String = extra.tempRetentionHint
    val daysTemplate: String = extra.daysTemplate
    val pendingReceivesLabel: String = extra.pendingReceivesLabel
    val pendingReceivesEmpty: String = extra.pendingReceivesEmpty
    val pendingReceivesSummaryTemplate: String = extra.pendingReceivesSummaryTemplate
    val discardPendingLabel: String = extra.discardPendingLabel
    val clearAllHistoryTitle: String = extra.clearAllHistoryTitle
    val clearAllHistoryLabel: String = extra.clearAllHistoryLabel
    val clearAllHistoryHint: String = extra.clearAllHistoryHint
    val clearAllHistoryConfirmTitle: String = extra.clearAllHistoryConfirmTitle
    val clearAllHistoryConfirmBody: String = extra.clearAllHistoryConfirmBody
    val batteryOptimizationLabel: String = extra.batteryOptimizationLabel
    val batteryOptimizationHint: String = extra.batteryOptimizationHint
    val openBatterySettingsLabel: String = extra.openBatterySettingsLabel
    val licenseLabel: String = extra.licenseLabel
    val copiedTextTemplate: String = extra.copiedTextTemplate
    val trustedCountTemplate: String = extra.trustedCountTemplate
    val incomingOfferBannerTitle: String = extra.incomingOfferBannerTitle
    val moreFilesTemplate: String = extra.moreFilesTemplate
    val pairingNotifyTitle: String = extra.pairingNotifyTitle
    val pairingNotifyBodyTemplate: String = extra.pairingNotifyBodyTemplate
    val transferDoneNotifyTitle: String = extra.transferDoneNotifyTitle
    val receiveFolderLabel: String = extra.receiveFolderLabel
    val defaultFolderValue: String = extra.defaultFolderValue
    val chooseFolderLabel: String = extra.chooseFolderLabel
    val resetDefaultLabel: String = extra.resetDefaultLabel
    val themeLabel: String = extra.themeLabel
    val themeHint: String = extra.themeHint
    val themeSystem: String = extra.themeSystem
    val themeLight: String = extra.themeLight
    val themeDark: String = extra.themeDark
    val accentLabel: String = extra.accentLabel
    val accentHint: String = extra.accentHint
    val accentMint: String = extra.accentMint
    val accentOcean: String = extra.accentOcean
    val accentViolet: String = extra.accentViolet
    val accentRose: String = extra.accentRose
    val accentAmber: String = extra.accentAmber
    val accentGraphite: String = extra.accentGraphite
    val languageLabel: String = extra.languageLabel
    val languageSystem: String = extra.languageSystem
    val languageVi: String = extra.languageVi
    val languageEn: String = extra.languageEn
    val appVersionLabel: String = extra.appVersionLabel
    val invalidAddressError: String = extra.invalidAddressError
    val peerOfflineError: String = extra.peerOfflineError
    val connectingToPeerMsg: String = extra.connectingToPeerMsg
    val pairingSuccessMsg: String = extra.pairingSuccessMsg
    val pairingFailedMsg: String = extra.pairingFailedMsg
    val settingsSavedMsg: String = extra.settingsSavedMsg
    val settingsSaveError: String = extra.settingsSaveError
    val startNodeError: String = extra.startNodeError
    val genericActionError: String = extra.genericActionError
    val shareItemsCountTemplate: String = extra.shareItemsCountTemplate
    val folderPermissionError: String = extra.folderPermissionError
    val sharePermissionError: String = extra.sharePermissionError
    val shareUnknownSizeError: String = extra.shareUnknownSizeError
    val shareTooManyFilesError: String = extra.shareTooManyFilesError
    val startupErrorTitle: String = extra.startupErrorTitle
    val startupIdentityErrorBody: String = extra.startupIdentityErrorBody
    val startupTrustErrorBody: String = extra.startupTrustErrorBody
    val startupGenericErrorBody: String = extra.startupGenericErrorBody
    val startupResetAction: String = extra.startupResetAction
    val startupRetryAction: String = extra.startupRetryAction
    val statusQueued: String = extra.statusQueued
    val statusWaitingPeer: String = extra.statusWaitingPeer
    val statusWaitingYou: String = extra.statusWaitingYou
    val statusSending: String = extra.statusSending
    val statusReceiving: String = extra.statusReceiving
    val statusVerifying: String = extra.statusVerifying
    val statusSaving: String = extra.statusSaving
    val statusReconnecting: String = extra.statusReconnecting
    val statusSent: String = extra.statusSent
    val statusSaved: String = extra.statusSaved
    val statusRejected: String = extra.statusRejected
    val statusCancelled: String = extra.statusCancelled
    val statusFailed: String = extra.statusFailed
    val previewSentTemplate: String = extra.previewSentTemplate
    val previewReceivedTemplate: String = extra.previewReceivedTemplate
    val fileCountTemplate: String = extra.fileCountTemplate
    val statusPaused: String = extra.statusPaused
    val pauseLabel: String = extra.pauseLabel
    val resumeLabel: String = extra.resumeLabel
    val attachCameraLabel: String = extra.attachCameraLabel
    val attachCameraDesc: String = extra.attachCameraDesc
    val pushClipboardLabel: String = extra.pushClipboardLabel
    val pushClipboardDesc: String = extra.pushClipboardDesc
    val clipboardSentNotice: String = extra.clipboardSentNotice
    val clipboardReceivedNoticeTemplate: String = extra.clipboardReceivedNoticeTemplate
    val queuedOfflineHint: String = extra.queuedOfflineHint
    val msgQueuedLabel: String = extra.msgQueuedLabel
    val qrScanTitle: String = extra.qrScanTitle
    val qrScanButtonLabel: String = extra.qrScanButtonLabel
    val qrScanHint: String = extra.qrScanHint
    val qrCameraPermissionTitle: String = extra.qrCameraPermissionTitle
    val qrCameraPermissionHint: String = extra.qrCameraPermissionHint
    val qrGrantPermissionLabel: String = extra.qrGrantPermissionLabel
    val qrOpeningWebHint: String = extra.qrOpeningWebHint
    val filterDevicesHint: String = extra.filterDevicesHint
    val multiSendStartLabel: String = extra.multiSendStartLabel
    val multiSendConfirmTemplate: String = extra.multiSendConfirmTemplate
    val pinPeerLabel: String = extra.pinPeerLabel
    val pinPeerHint: String = extra.pinPeerHint
    val nicknameLabel: String = extra.nicknameLabel
    val nicknameHint: String = extra.nicknameHint
    val clipboardSyncPeerLabel: String = extra.clipboardSyncPeerLabel
    val clipboardSyncPeerHint: String = extra.clipboardSyncPeerHint
    val peerReceiveFolderLabel: String = extra.peerReceiveFolderLabel
    val peerReceiveFolderDefault: String = extra.peerReceiveFolderDefault
    val visibleLabel: String = extra.visibleLabel
    val visibleHint: String = extra.visibleHint
    val deltaSyncLabel: String = extra.deltaSyncLabel
    val deltaSyncHint: String = extra.deltaSyncHint
    val receiptsTitle: String = extra.receiptsTitle
    val receiptsHint: String = extra.receiptsHint
    val receiptsOpenLabel: String = extra.receiptsOpenLabel
    val receiptsEmptyHint: String = extra.receiptsEmptyHint
    val verifyReceiptFileLabel: String = extra.verifyReceiptFileLabel
    val receiptVerifiedTrustedStatus: String = extra.receiptVerifiedTrustedStatus
    val receiptVerifiedUnknownStatus: String = extra.receiptVerifiedUnknownStatus
    val receiptInvalidStatus: String = extra.receiptInvalidStatus
    val exportLogsLabel: String = extra.exportLogsLabel
    val exportLogsHint: String = extra.exportLogsHint
    val exportLogsSuccessNotice: String = extra.exportLogsSuccessNotice
    val exportLogsErrorNotice: String = extra.exportLogsErrorNotice
    val issuesTitle: String = extra.issuesTitle
    val issuesHint: String = extra.issuesHint
    val issuesOpenLabel: String = extra.issuesOpenLabel
    val issuesLaunchErrorTemplate: String = extra.issuesLaunchErrorTemplate
    val cameraCaptureError: String = extra.cameraCaptureError
    val cameraPermissionDeniedNotice: String = extra.cameraPermissionDeniedNotice
    val addMoreFilesLabel: String = extra.addMoreFilesLabel
    val removeAttachmentLabel: String = extra.removeAttachmentLabel
    val errIdentityMismatch: String = extra.errIdentityMismatch
    val errPeerRejectedTrust: String = extra.errPeerRejectedTrust
    val errProtocolVersionMismatch: String = extra.errProtocolVersionMismatch
    val errWifiIsolation: String = extra.errWifiIsolation
    val isEnglish: Boolean = extra.isEnglish
    val fileDetailsLabel: String = extra.fileDetailsLabel
    val sharedMediaSectionTitle: String = extra.sharedMediaSectionTitle
    val sharedTabPhotos: String = extra.sharedTabPhotos
    val sharedTabFiles: String = extra.sharedTabFiles
    val sharedTabLinks: String = extra.sharedTabLinks
    val noSharedPhotosHint: String = extra.noSharedPhotosHint
    val noSharedFilesHint: String = extra.noSharedFilesHint
    val noSharedLinksHint: String = extra.noSharedLinksHint
}

internal data class UiCopyBase(
    val appTitle: String,
    val thisDeviceLabel: String,
    val addressLabel: String,
    val copyAddressLabel: String,
    val copiedAddressTemplate: String,
    val transfersActiveTemplate: String,
    val pairNewDeviceLabel: String,
    val settingsTitle: String,
    val selectDeviceHint: String,
    val noDevicesTitle: String,
    val noDevicesHint: String,
    val onlineLabel: String,
    val offlineLabel: String,
    val shareBannerTitle: String,
    val shareBannerHint: String,
    val backLabel: String,
    val cancelLabel: String,
    val closeLabel: String,
    val confirmLabel: String,
    val connectLabel: String,
    val reconnectLabel: String,
    val saveLabel: String,
    val copyLabel: String,
    val deleteMessageLabel: String,
    val deletePhotoLabel: String,
    val deletePhotoBatchLabel: String,
    val deleteFileLabel: String,
    val copiedMessageNotice: String,
    val shareLabel: String,
    val switchOn: String,
    val switchOff: String,
    val onboardingTitle: String,
    val onboardingSubtitle: String,
    val onboardingStartLabel: String,
    val onboardingNotificationHint: String,
    val noWifiBanner: String,
    val peerWaitingOfferHint: String,
    val statusReadyLabel: String,
    val statusHiddenLabel: String,
    val statusVisibleLabel: String,
    val thisDeviceInfoTitle: String,
    val deviceInfoLabel: String,
    val openFileLabel: String,
    val viewAllFilesTemplate: String,
    val filesListTitle: String,
    val cannotOpenFileError: String,
    val chatEmptyHint: String,
    val messageHint: String,
    val attachLabel: String,
    val attachPhotosLabel: String,
    val attachPhotosDesc: String,
    val attachFilesLabel: String,
    val attachFilesDesc: String,
    val attachFolderLabel: String,
    val attachFolderDesc: String,
    val pasteClipboardLabel: String,
    val pasteClipboardDesc: String,
    val clipboardEmptyNotice: String,
    val searchChatHint: String,
    val searchNoResults: String,
    val scrollToBottomLabel: String,
    val showMoreLabel: String,
    val showLessLabel: String,
    val sendLabel: String,
    val resendLabel: String,
    val alwaysAcceptFromPeerLabel: String,
    val connectByIpLabel: String,
    val connectByIpHint: String,
    val offlineComposerNotice: String,
    val todayTemplate: String,
    val yesterdayTemplate: String,
    val dateShortPattern: String,
    val dateLongPattern: String,
    val etaTemplate: String,
    val secondsTemplate: String,
    val minutesTemplate: String,
    val hoursTemplate: String,
    val saveToTemplate: String,
    val acceptLabel: String,
    val rejectLabel: String,
    val cancelTransferLabel: String,
    val secureConnectionLabel: String,
    val securityDetailsLabel: String,
    val peerCustomSectionLabel: String,
    val autoAcceptPeerLabel: String,
    val autoAcceptPeerHint: String,
    val connectionSectionLabel: String,
    val deviceIdTemplate: String,
    val copyDeviceIdLabel: String,
    val clearPeerHistoryLabel: String,
    val clearPeerHistoryConfirmTitle: String,
    val clearPeerHistoryConfirmBody: String,
    val historyClearedNotice: String,
    val unpairLabel: String,
    val unpairConfirmTitle: String,
    val unpairConfirmNamedTitle: String,
    val unpairConfirmBody: String,
    val discoverTitle: String,
    val discoverHint: String,
    val rescanLabel: String,
    val scanningLabel: String,
    val waitPairingTitle: String,
    val waitPairingActiveHint: String,
    val waitPairingInactiveHint: String,
    val listViewLabel: String,
    val circleViewLabel: String,
    val youLabel: String,
    val notPairedLabel: String,
    val pairedLabel: String,
    val radarEmpty: String,
    val manualAddressButtonLabel: String,
    val manualAddressPlaceholder: String,
    val manualAddressHint: String,
    val pairButtonLabel: String,
    val localEndpointLabel: String,
    val localEndpointEmpty: String,
    val pairingTitle: String,
    val pairingCompareHint: String,
    val pairingRequestHint: String,
    val pairingCodeLabel: String,
    val pairingPeerTemplate: String,
    val pairingKnownNameTemplate: String,
    val pairingRenameTemplate: String,
    val pairingCountdownTemplate: String,
    val pairingWarningTemplate: String,
    val pairingWaitingPeer: String,
    val pairMatchLabel: String,
    val pairNoMatchLabel: String,
    val sectionGeneral: String,
    val sectionAppearance: String,
    val sectionDevicesPrivacy: String,
    val sectionAdvanced: String,
    val identityLabel: String,
    val deviceNameLabel: String,
    val deviceNameHint: String,
    val stealthLabel: String,
    val stealthHint: String,
    val backgroundListenLabel: String,
    val backgroundListenHint: String,
    val backgroundListenTimeoutNotice: String,
    val autoAcceptLabel: String,
    val autoAcceptHint: String,
)

internal data class UiCopyExtra(
    val acceptTimeoutLabel: String,
    val acceptTimeoutHint: String,
    val speedLimitLabel: String,
    val speedLimitHint: String,
    val speedUnlimited: String,
    val subfolderPerTransferLabel: String,
    val subfolderPerTransferHint: String,
    val tempRetentionLabel: String,
    val tempRetentionHint: String,
    val daysTemplate: String,
    val pendingReceivesLabel: String,
    val pendingReceivesEmpty: String,
    val pendingReceivesSummaryTemplate: String,
    val discardPendingLabel: String,
    val clearAllHistoryTitle: String,
    val clearAllHistoryLabel: String,
    val clearAllHistoryHint: String,
    val clearAllHistoryConfirmTitle: String,
    val clearAllHistoryConfirmBody: String,
    val batteryOptimizationLabel: String,
    val batteryOptimizationHint: String,
    val openBatterySettingsLabel: String,
    val licenseLabel: String,
    val copiedTextTemplate: String,
    val trustedCountTemplate: String,
    val incomingOfferBannerTitle: String,
    val moreFilesTemplate: String,
    val pairingNotifyTitle: String,
    val pairingNotifyBodyTemplate: String,
    val transferDoneNotifyTitle: String,
    val receiveFolderLabel: String,
    val defaultFolderValue: String,
    val chooseFolderLabel: String,
    val resetDefaultLabel: String,
    val themeLabel: String,
    val themeHint: String,
    val themeSystem: String,
    val themeLight: String,
    val themeDark: String,
    val accentLabel: String,
    val accentHint: String,
    val accentMint: String,
    val accentOcean: String,
    val accentViolet: String,
    val accentRose: String,
    val accentAmber: String,
    val accentGraphite: String,
    val languageLabel: String,
    val languageSystem: String,
    val languageVi: String,
    val languageEn: String,
    val appVersionLabel: String,
    val invalidAddressError: String,
    val peerOfflineError: String,
    val connectingToPeerMsg: String,
    val pairingSuccessMsg: String,
    val pairingFailedMsg: String,
    val settingsSavedMsg: String,
    val settingsSaveError: String,
    val startNodeError: String,
    val genericActionError: String,
    val shareItemsCountTemplate: String,
    val folderPermissionError: String,
    val sharePermissionError: String,
    val shareUnknownSizeError: String,
    val shareTooManyFilesError: String,
    val startupErrorTitle: String,
    val startupIdentityErrorBody: String,
    val startupTrustErrorBody: String,
    val startupGenericErrorBody: String,
    val startupResetAction: String,
    val startupRetryAction: String,
    val statusQueued: String,
    val statusWaitingPeer: String,
    val statusWaitingYou: String,
    val statusSending: String,
    val statusReceiving: String,
    val statusVerifying: String,
    val statusSaving: String,
    val statusReconnecting: String,
    val statusSent: String,
    val statusSaved: String,
    val statusRejected: String,
    val statusCancelled: String,
    val statusFailed: String,
    val previewSentTemplate: String,
    val previewReceivedTemplate: String,
    val fileCountTemplate: String,
    val statusPaused: String,
    val pauseLabel: String,
    val resumeLabel: String,
    val attachCameraLabel: String,
    val attachCameraDesc: String,
    val pushClipboardLabel: String,
    val pushClipboardDesc: String,
    val clipboardSentNotice: String,
    val clipboardReceivedNoticeTemplate: String,
    val queuedOfflineHint: String,
    val msgQueuedLabel: String,
    val qrScanTitle: String,
    val qrScanButtonLabel: String,
    val qrScanHint: String,
    val qrCameraPermissionTitle: String,
    val qrCameraPermissionHint: String,
    val qrGrantPermissionLabel: String,
    val qrOpeningWebHint: String,
    val filterDevicesHint: String,
    val multiSendStartLabel: String,
    val multiSendConfirmTemplate: String,
    val pinPeerLabel: String,
    val pinPeerHint: String,
    val nicknameLabel: String,
    val nicknameHint: String,
    val clipboardSyncPeerLabel: String,
    val clipboardSyncPeerHint: String,
    val peerReceiveFolderLabel: String,
    val peerReceiveFolderDefault: String,
    val visibleLabel: String,
    val visibleHint: String,
    val deltaSyncLabel: String,
    val deltaSyncHint: String,
    val receiptsTitle: String,
    val receiptsHint: String,
    val receiptsOpenLabel: String,
    val receiptsEmptyHint: String,
    val verifyReceiptFileLabel: String,
    val receiptVerifiedTrustedStatus: String,
    val receiptVerifiedUnknownStatus: String,
    val receiptInvalidStatus: String,
    val exportLogsLabel: String,
    val exportLogsHint: String,
    val exportLogsSuccessNotice: String,
    val exportLogsErrorNotice: String,
    val issuesTitle: String,
    val issuesHint: String,
    val issuesOpenLabel: String,
    val issuesLaunchErrorTemplate: String,
    val cameraCaptureError: String,
    val cameraPermissionDeniedNotice: String,
    val addMoreFilesLabel: String,
    val removeAttachmentLabel: String,
    val errIdentityMismatch: String,
    val errPeerRejectedTrust: String,
    val errProtocolVersionMismatch: String,
    val errWifiIsolation: String,
    val isEnglish: Boolean,
    val fileDetailsLabel: String,
    val sharedMediaSectionTitle: String,
    val sharedTabPhotos: String,
    val sharedTabFiles: String,
    val sharedTabLinks: String,
    val noSharedPhotosHint: String,
    val noSharedFilesHint: String,
    val noSharedLinksHint: String,
)

private val VietnameseCopy =
    UiCopy(
        base =
            UiCopyBase(
                appTitle = "ZCL Teleport",
                thisDeviceLabel = "Máy này",
                addressLabel = "Địa chỉ:",
                copyAddressLabel = "Chép địa chỉ",
                copiedAddressTemplate = "Đã chép địa chỉ %s",
                transfersActiveTemplate = "Đang truyền %d lượt",
                pairNewDeviceLabel = "Tìm máy mới",
                settingsTitle = "Cài đặt",
                selectDeviceHint = "Chọn một máy bên trái để trò chuyện và gửi file.",
                noDevicesTitle = "Chưa ghép đôi với máy nào",
                noDevicesHint = "Bấm “Tìm máy mới” để tìm máy cùng mạng Wi-Fi hoặc nhập địa chỉ IP.",
                onlineLabel = "Trực tuyến",
                offlineLabel = "Ngoại tuyến",
                shareBannerTitle = "Sẵn sàng gửi nội dung đã chọn",
                shareBannerHint = "Chạm vào một máy bên dưới để gửi ngay.",
                backLabel = "Quay lại",
                cancelLabel = "Hủy",
                closeLabel = "Đóng",
                confirmLabel = "Xác nhận",
                connectLabel = "Kết nối",
                reconnectLabel = "Kết nối lại",
                saveLabel = "Lưu",
                copyLabel = "Sao chép",
                deleteMessageLabel = "Xóa tin nhắn",
                deletePhotoLabel = "Xóa ảnh",
                deletePhotoBatchLabel = "Xóa nhóm ảnh",
                deleteFileLabel = "Xóa file",
                copiedMessageNotice = "Đã sao chép.",
                shareLabel = "Chia sẻ",
                switchOn = "Bật",
                switchOff = "Tắt",
                onboardingTitle = "Chào mừng đến ZCL Teleport",
                onboardingSubtitle =
                    "Gửi file, ảnh và tin nhắn trực tiếp qua Wi-Fi nội bộ, không qua đám mây hay máy chủ ngoài.",
                onboardingStartLabel = "Bắt đầu",
                onboardingNotificationHint =
                    "Cho phép thông báo để nhận cảnh báo khi có file mới hoặc lời mời ghép đôi.",
                noWifiBanner = "Chưa có địa chỉ Wi-Fi nội bộ. Hãy kết nối Wi-Fi hoặc bật điểm phát di động.",
                peerWaitingOfferHint = "Đang chờ bạn nhận file",
                statusReadyLabel = "Sẵn sàng nhận",
                statusHiddenLabel = "Đang ẩn",
                statusVisibleLabel = "Hiển thị",
                thisDeviceInfoTitle = "Địa chỉ máy này",
                deviceInfoLabel = "Thông tin máy",
                openFileLabel = "Mở file",
                viewAllFilesTemplate = "Xem %d file",
                filesListTitle = "Danh sách file",
                cannotOpenFileError = "Không tìm thấy ứng dụng để mở file này.",
                chatEmptyHint = "Chưa có tin nhắn hay file nào. Gửi lời chào hoặc chọn ảnh, file để truyền.",
                messageHint = "Nhập tin nhắn...",
                attachLabel = "Đính kèm",
                attachPhotosLabel = "Ảnh và video",
                attachPhotosDesc = "Chọn nhanh từ thư viện ảnh",
                attachFilesLabel = "Chọn file",
                attachFilesDesc = "Tài liệu, file nén hoặc bất kỳ định dạng nào",
                attachFolderLabel = "Chọn thư mục",
                attachFolderDesc = "Chọn thư mục thêm vào lượt gửi",
                pasteClipboardLabel = "Dán từ bộ nhớ tạm",
                pasteClipboardDesc = "Dán ảnh, file hoặc văn bản vừa sao chép",
                clipboardEmptyNotice = "Bộ nhớ tạm hiện đang trống.",
                searchChatHint = "Tìm tin nhắn hoặc tên file…",
                searchNoResults = "Không tìm thấy nội dung phù hợp.",
                scrollToBottomLabel = "Tin mới",
                showMoreLabel = "Xem thêm",
                showLessLabel = "Thu gọn",
                sendLabel = "Gửi",
                resendLabel = "Gửi lại",
                alwaysAcceptFromPeerLabel = "Luôn nhận từ thiết bị này",
                connectByIpLabel = "Kết nối bằng IP…",
                connectByIpHint = "Nhập địa chỉ IP (hoặc IP:cổng) của máy này khi đổi mạng hoặc không tự thấy nhau.",
                offlineComposerNotice = "Máy này đang ngoại tuyến. Kết nối lại để gửi tin nhắn và file.",
                todayTemplate = "Hôm nay %s",
                yesterdayTemplate = "Hôm qua %s",
                dateShortPattern = "dd/MM",
                dateLongPattern = "dd/MM/yyyy",
                etaTemplate = "còn %s",
                secondsTemplate = "%d giây",
                minutesTemplate = "%d phút",
                hoursTemplate = "%d giờ",
                saveToTemplate = "Lưu vào: %s",
                acceptLabel = "Nhận",
                rejectLabel = "Từ chối",
                cancelTransferLabel = "Hủy lượt truyền",
                secureConnectionLabel = "Kết nối mã hóa an toàn",
                securityDetailsLabel = "Chi tiết bảo mật",
                peerCustomSectionLabel = "Tùy chỉnh cho máy này",
                autoAcceptPeerLabel = "Tự động nhận file",
                autoAcceptPeerHint = "Không hỏi lại khi riêng máy này gửi file.",
                connectionSectionLabel = "Kết nối và bảo mật",
                deviceIdTemplate = "Mã máy: %s",
                copyDeviceIdLabel = "Chép mã máy",
                clearPeerHistoryLabel = "Xóa lịch sử với máy này…",
                clearPeerHistoryConfirmTitle = "Xóa lịch sử với %s?",
                clearPeerHistoryConfirmBody =
                    "Toàn bộ tin nhắn và nhật ký truyền trong ứng dụng với máy này sẽ bị xóa. " +
                        "File đã lưu trên máy vẫn giữ nguyên.",
                historyClearedNotice = "Đã xóa lịch sử.",
                unpairLabel = "Hủy ghép đôi…",
                unpairConfirmTitle = "Hủy ghép đôi máy này?",
                unpairConfirmNamedTitle = "Hủy ghép đôi với %s?",
                unpairConfirmBody = "Kết nối sẽ bị ngắt ngay và cần ghép lại bằng mã 6 số nếu muốn dùng tiếp.",
                discoverTitle = "Tìm máy mới",
                discoverHint = "Bấm vào một máy để ghép đôi. Máy đã ghép đôi hiện mờ.",
                rescanLabel = "Quét lại",
                scanningLabel = "Đang quét…",
                waitPairingTitle = "Chờ ghép đôi tạm thời",
                waitPairingActiveHint =
                    "Đang bật chế độ ẩn, nhưng máy này tạm hiện để máy khác ghép đôi khi bạn mở trang này.",
                waitPairingInactiveHint = "Máy này đang ẩn với máy lạ. Bật tạm để máy kia nhìn thấy và ghép đôi.",
                listViewLabel = "Dạng danh sách",
                circleViewLabel = "Dạng vòng tròn",
                youLabel = "Bạn",
                notPairedLabel = "Chưa ghép đôi",
                pairedLabel = "Đã ghép",
                radarEmpty = "Chưa thấy máy nào trong mạng. Hãy mở ZCL Teleport trên máy kia hoặc nhập IP.",
                manualAddressButtonLabel = "Kết nối bằng IP",
                manualAddressPlaceholder = "Nhập IP…",
                manualAddressHint =
                    "Dùng khi phát Wi-Fi từ điện thoại hoặc máy kia không hiện tự động. Ví dụ 192.168.1.5.",
                pairButtonLabel = "Ghép đôi",
                localEndpointLabel = "Địa chỉ máy này (nhập trên máy kia)",
                localEndpointEmpty = "Chưa có địa chỉ Wi-Fi nội bộ",
                pairingTitle = "Ghép đôi",
                pairingCompareHint = "Hãy so mã dưới đây với mã trên màn hình máy kia.",
                pairingRequestHint = "Có yêu cầu ghép đôi. Hãy so mã dưới đây với mã trên màn hình máy kia.",
                pairingCodeLabel = "Mã ghép đôi",
                pairingPeerTemplate = "Máy kết nối: “%1\$s” (%3\$s · %2\$s).",
                pairingKnownNameTemplate = "Đã ghép đôi trước đó với tên “%1\$s”.",
                pairingRenameTemplate = "Đã ghép đôi trước đó với tên “%1\$s”, sẽ đổi thành “%2\$s”.",
                pairingCountdownTemplate = "Còn %d giây để xác nhận",
                pairingWarningTemplate =
                    "Cảnh báo: máy này đã hiện %d mã ghép đôi trong 1 phút qua. Nếu bạn không tự ghép đôi nhiều " +
                        "lần như vậy, có thể có người đang thử giả mạo: hãy bấm “Không trùng”.",
                pairingWaitingPeer = "Đã xác nhận mã. Đang chờ máy kia xác nhận.",
                pairMatchLabel = "Trùng khớp",
                pairNoMatchLabel = "Không trùng",
                sectionGeneral = "Chung",
                sectionAppearance = "Giao diện",
                sectionDevicesPrivacy = "Thiết bị & Riêng tư",
                sectionAdvanced = "Nâng cao",
                identityLabel = "Mã nhận diện máy này",
                deviceNameLabel = "Tên máy",
                deviceNameHint =
                    "Tên này hiện với mọi máy trong cùng mạng, kể cả máy lạ chưa ghép đôi. " +
                        "Nếu không muốn lộ tên mình, hãy đặt tên khác.",
                stealthLabel = "Ẩn với máy chưa ghép đôi",
                stealthHint = "Máy lạ không thấy máy này khi tìm; chỉ máy đã ghép đôi kết nối được.",
                backgroundListenLabel = "Giữ trực tuyến khi thu nhỏ",
                backgroundListenHint =
                    "Giữ máy luôn trực tuyến để nhận file và ghép đôi khi app còn trong Ứng dụng gần đây; " +
                        "vuốt tắt app sẽ chạy nốt lượt truyền rồi dừng hẳn.",
                backgroundListenTimeoutNotice =
                    "Hệ thống đã tạm dừng nhận file khi chạy nền do hết hạn mức chạy nền. Bật lại khi cần.",
                autoAcceptLabel = "Tự động nhận file",
                autoAcceptHint = "Không hỏi lại khi máy đã ghép đôi gửi file.",
            ),
        extra =
            UiCopyExtra(
                acceptTimeoutLabel = "Thời gian chờ trả lời",
                acceptTimeoutHint = "Lời mời nhận file tự hủy nếu không trả lời trong khoảng này.",
                speedLimitLabel = "Giới hạn tốc độ gửi",
                speedLimitHint = "Giảm tốc độ gửi để không chiếm hết Wi-Fi.",
                speedUnlimited = "Không giới hạn",
                subfolderPerTransferLabel = "Tạo thư mục con cho mỗi lượt nhận",
                subfolderPerTransferHint = "Gom các lượt nhận nhiều file vào thư mục riêng theo tên máy và thời gian.",
                tempRetentionLabel = "Giữ phần nhận dở trong",
                tempRetentionHint = "File nhận dở quá thời hạn này sẽ tự được dọn để giải phóng bộ nhớ.",
                daysTemplate = "%d ngày",
                pendingReceivesLabel = "Lượt nhận đang dở",
                pendingReceivesEmpty = "Không có lượt nhận dở dang hay file tạm tồn đọng.",
                pendingReceivesSummaryTemplate = "%1\$d lượt đang chờ nối lại · %2\$s tạm",
                discardPendingLabel = "Xóa tất cả",
                clearAllHistoryTitle = "Lịch sử truyền file",
                clearAllHistoryLabel = "Xóa toàn bộ lịch sử…",
                clearAllHistoryHint =
                    "Xóa tất cả tin nhắn và nhật ký truyền trong ứng dụng. File đã nhận trên bộ nhớ vẫn giữ nguyên.",
                clearAllHistoryConfirmTitle = "Xóa toàn bộ lịch sử?",
                clearAllHistoryConfirmBody =
                    "Mọi tin nhắn và danh sách lượt truyền đã hoàn tất sẽ bị xóa khỏi ứng dụng.",
                batteryOptimizationLabel = "Chạy nền ổn định (Tối ưu pin)",
                batteryOptimizationHint =
                    "Nếu máy tự tắt ứng dụng khi tắt màn hình, hãy chọn “Không hạn chế” cho ZCL Teleport " +
                        "trong cài đặt pin.",
                openBatterySettingsLabel = "Mở cài đặt pin",
                licenseLabel = "Giấy phép mã nguồn mở",
                copiedTextTemplate = "Đã chép %s",
                trustedCountTemplate = "%d thiết bị",
                incomingOfferBannerTitle = "%s muốn gửi file",
                moreFilesTemplate = "+%d file khác",
                pairingNotifyTitle = "Yêu cầu ghép đôi mới",
                pairingNotifyBodyTemplate = "%1\$s muốn ghép đôi. Mở ứng dụng để đối chiếu mã %2\$s.",
                transferDoneNotifyTitle = "Đã nhận xong từ %s",
                receiveFolderLabel = "Thư mục nhận",
                defaultFolderValue = "Mặc định (Download/ZCL Teleport)",
                chooseFolderLabel = "Đổi…",
                resetDefaultLabel = "Về mặc định",
                themeLabel = "Chế độ màu",
                themeHint = "Chọn “Theo hệ thống” để ZCL Teleport đổi sáng/tối cùng máy.",
                themeSystem = "Theo hệ thống",
                themeLight = "Sáng",
                themeDark = "Tối",
                accentLabel = "Màu nhấn",
                accentHint = "Dùng cho nút chính, thanh tiến độ và khung file gửi đi.",
                accentMint = "Bạc hà",
                accentOcean = "Đại dương",
                accentViolet = "Tím",
                accentRose = "Hồng",
                accentAmber = "Hổ phách",
                accentGraphite = "Than chì",
                languageLabel = "Ngôn ngữ",
                languageSystem = "Theo hệ thống",
                languageVi = "Tiếng Việt",
                languageEn = "English",
                appVersionLabel = "Phiên bản",
                invalidAddressError = "Địa chỉ IP hoặc cổng không hợp lệ.",
                peerOfflineError = "Máy này hiện chưa kết nối.",
                connectingToPeerMsg = "Đang kết nối tới máy...",
                pairingSuccessMsg = "Ghép đôi thành công.",
                pairingFailedMsg = "Ghép đôi không thành công hoặc đã bị từ chối.",
                settingsSavedMsg = "Đã lưu cài đặt.",
                settingsSaveError = "Chưa lưu được cài đặt. Hãy thử lại.",
                startNodeError = "Không khởi động được kết nối mạng nội bộ. Hãy kiểm tra Wi-Fi rồi thử lại.",
                genericActionError = "Thao tác chưa hoàn tất. Hãy thử lại.",
                shareItemsCountTemplate = "%d mục",
                folderPermissionError = "Không giữ được quyền ghi lâu dài cho thư mục vừa chọn.",
                sharePermissionError = "Không còn quyền đọc file hoặc thư mục đã chọn.",
                shareUnknownSizeError = "Không xác định được kích thước file nguồn: %s",
                shareTooManyFilesError = "Vượt quá giới hạn %d file mỗi lượt gửi.",
                startupErrorTitle = "Không thể khởi tạo dữ liệu ứng dụng",
                startupIdentityErrorBody =
                    "Chứng chỉ hoặc khóa thiết bị bị hỏng (hoặc khóa bảo mật phần cứng không còn khả dụng). " +
                        "Đặt lại danh tính sẽ tạo mã nhận diện mới và cần ghép đôi lại với các máy khác.",
                startupTrustErrorBody =
                    "Danh sách máy đã ghép đôi bị hỏng không thể đọc được. " +
                        "Đặt lại danh sách sẽ xóa các ghép đôi cũ để ứng dụng khởi động lại bình thường.",
                startupGenericErrorBody = "Lỗi khởi động nút mạng nội bộ: %s",
                startupResetAction = "Đặt lại dữ liệu hỏng và thử lại",
                startupRetryAction = "Thử lại",
                statusQueued = "Đang xếp hàng",
                statusWaitingPeer = "Đang chờ trả lời",
                statusWaitingYou = "Đang chờ bạn trả lời",
                statusSending = "Đang gửi",
                statusReceiving = "Đang nhận",
                statusVerifying = "Đang kiểm tra…",
                statusSaving = "Đang lưu file…",
                statusReconnecting = "Đang nối lại…",
                statusSent = "Hoàn tất",
                statusSaved = "Hoàn tất",
                statusRejected = "Đã từ chối",
                statusCancelled = "Đã hủy",
                statusFailed = "Lỗi",
                previewSentTemplate = "Đã gửi %s",
                previewReceivedTemplate = "Đã nhận %s",
                fileCountTemplate = "%d file",
                statusPaused = "Đã tạm dừng",
                pauseLabel = "Tạm dừng",
                resumeLabel = "Tiếp tục",
                attachCameraLabel = "Chụp ảnh",
                attachCameraDesc = "Mở máy ảnh chụp và thêm vào lượt gửi",
                pushClipboardLabel = "Gửi bộ nhớ tạm",
                pushClipboardDesc = "Đẩy nhanh chữ hoặc ảnh đang sao chép sang máy kia",
                clipboardSentNotice = "Đã gửi bộ nhớ tạm.",
                clipboardReceivedNoticeTemplate = "Đã nhận bộ nhớ tạm từ %s.",
                queuedOfflineHint = "Máy đang ngoại tuyến — tin nhắn và file sẽ xếp hàng tự gửi khi nối lại.",
                msgQueuedLabel = "Đang chờ gửi",
                qrScanTitle = "Quét mã QR",
                qrScanButtonLabel = "Quét mã QR",
                qrScanHint = "Đưa mã QR ghép đôi hoặc liên kết Web LAN Hub vào khung.",
                qrCameraPermissionTitle = "Cần quyền máy ảnh",
                qrCameraPermissionHint = "Cho phép dùng máy ảnh để quét mã QR kết nối nhanh trong mạng nội bộ.",
                qrGrantPermissionLabel = "Cấp quyền máy ảnh",
                qrOpeningWebHint = "Đang mở liên kết Web LAN Hub trên trình duyệt…",
                filterDevicesHint = "Tìm máy đã ghép đôi…",
                multiSendStartLabel = "Chọn nhiều máy",
                multiSendConfirmTemplate = "Gửi tới %d máy",
                pinPeerLabel = "Ghim lên đầu danh sách",
                pinPeerHint = "Luôn giữ máy này ở đầu Trang chính.",
                nicknameLabel = "Biệt danh cục bộ",
                nicknameHint = "Tên hiển thị riêng trên máy bạn (để trống dùng tên gốc).",
                clipboardSyncPeerLabel = "Đồng bộ bộ nhớ tạm",
                clipboardSyncPeerHint = "Tự nhận văn bản và ảnh từ bộ nhớ tạm của máy này.",
                peerReceiveFolderLabel = "Thư mục nhận riêng",
                peerReceiveFolderDefault = "Theo thư mục nhận mặc định",
                visibleLabel = "Hiện máy trên mạng nội bộ",
                visibleHint = "Cho phép các máy cùng Wi-Fi nhìn thấy thiết bị này trên Radar.",
                deltaSyncLabel = "Đồng bộ thông minh (Smart Delta)",
                deltaSyncHint = "Chỉ truyền phần thay đổi khi gửi lại file cập nhật cùng tên.",
                receiptsTitle = "Biên lai ký số",
                receiptsHint = "Xem và kiểm tra biên lai xác thực của các lượt truyền hoàn tất.",
                receiptsOpenLabel = "Xem biên lai",
                receiptsEmptyHint = "Chưa có biên lai nào được lưu.",
                verifyReceiptFileLabel = "Kiểm tra file…",
                receiptVerifiedTrustedStatus = "Chữ ký hợp lệ · Người ký tin cậy",
                receiptVerifiedUnknownStatus = "Chữ ký hợp lệ · Máy chưa ghép đôi",
                receiptInvalidStatus = "Biên lai không hợp lệ",
                exportLogsLabel = "Xuất file log chẩn đoán",
                exportLogsHint = "Lưu thông tin kết nối và trạng thái truyền (không gồm nội dung chat hay clipboard).",
                exportLogsSuccessNotice = "Đã xuất log chẩn đoán.",
                exportLogsErrorNotice = "Không ghi được file log.",
                issuesTitle = "Góp ý và báo lỗi",
                issuesHint =
                    "Mở trang GitHub Issues trên trình duyệt để gửi góp ý hoặc báo lỗi " +
                        "(có thể đính kèm file log đã xuất ở trên).",
                issuesOpenLabel = "Mở trang báo lỗi…",
                issuesLaunchErrorTemplate = "Không mở được trình duyệt. Hãy truy cập thủ công: %s",
                cameraCaptureError = "Không mở được máy ảnh để chụp ảnh.",
                cameraPermissionDeniedNotice = "Cần cấp quyền máy ảnh để chụp ảnh.",
                addMoreFilesLabel = "Thêm ảnh hoặc file vào lượt gửi",
                removeAttachmentLabel = "Bỏ khỏi lượt gửi",
                errIdentityMismatch =
                    "Chứng chỉ của máy kia đã thay đổi! " +
                        "Hãy hủy ghép đôi và ghép lại bằng mã 6 số nếu máy đó vừa cài lại.",
                errPeerRejectedTrust = "Máy kia đã hủy ghép đôi với bạn. Hãy ghép đôi lại bằng mã 6 số.",
                errProtocolVersionMismatch =
                    "Phiên bản ZCL Teleport trên hai máy không tương thích. Hãy cập nhật lên bản mới nhất.",
                errWifiIsolation =
                    "Không nối được tới máy kia. Hãy kiểm tra hai máy cùng mạng Wi-Fi và tắt chế độ cô lập máy khách.",
                isEnglish = false,
                fileDetailsLabel = "Chi tiết file",
                sharedMediaSectionTitle = "Ảnh & file đã chia sẻ",
                sharedTabPhotos = "Ảnh",
                sharedTabFiles = "File",
                sharedTabLinks = "Liên kết",
                noSharedPhotosHint = "Chưa có ảnh nào được chia sẻ.",
                noSharedFilesHint = "Chưa có file nào được chia sẻ.",
                noSharedLinksHint = "Chưa có liên kết nào.",
            ),
    )

private val EnglishCopy =
    UiCopy(
        base =
            UiCopyBase(
                appTitle = "ZCL Teleport",
                thisDeviceLabel = "This device",
                addressLabel = "Address:",
                copyAddressLabel = "Copy address",
                copiedAddressTemplate = "Copied address %s",
                transfersActiveTemplate = "%d transfer(s) in progress",
                pairNewDeviceLabel = "Find devices",
                settingsTitle = "Settings",
                selectDeviceHint = "Pick a device on the left to chat and send files.",
                noDevicesTitle = "No paired devices yet",
                noDevicesHint = "Tap “Find devices” to find devices on the same Wi-Fi or enter an IP address.",
                onlineLabel = "Online",
                offlineLabel = "Offline",
                shareBannerTitle = "Ready to send shared items",
                shareBannerHint = "Tap a device below to send right away.",
                backLabel = "Back",
                cancelLabel = "Cancel",
                closeLabel = "Close",
                confirmLabel = "Confirm",
                connectLabel = "Connect",
                reconnectLabel = "Reconnect",
                saveLabel = "Save",
                copyLabel = "Copy",
                deleteMessageLabel = "Delete message",
                deletePhotoLabel = "Delete photo",
                deletePhotoBatchLabel = "Delete photos",
                deleteFileLabel = "Delete file",
                copiedMessageNotice = "Copied.",
                shareLabel = "Share",
                switchOn = "On",
                switchOff = "Off",
                onboardingTitle = "Welcome to ZCL Teleport",
                onboardingSubtitle =
                    "Send files, photos, and notes directly over local Wi-Fi without cloud or external servers.",
                onboardingStartLabel = "Start",
                onboardingNotificationHint =
                    "Allow notifications to get alerts for incoming files and pairing requests.",
                noWifiBanner = "No local Wi-Fi address detected. Connect to Wi-Fi or enable your mobile hotspot.",
                peerWaitingOfferHint = "Waiting for you to accept files",
                statusReadyLabel = "Ready to receive",
                statusHiddenLabel = "Hidden",
                statusVisibleLabel = "Visible",
                thisDeviceInfoTitle = "This device address",
                deviceInfoLabel = "Device info",
                openFileLabel = "Open file",
                viewAllFilesTemplate = "View %d files",
                filesListTitle = "Files",
                cannotOpenFileError = "No app available to open this file.",
                chatEmptyHint = "No messages or files yet. Send a note or pick photos and files to share.",
                messageHint = "Write a message...",
                attachLabel = "Attach",
                attachPhotosLabel = "Photos & videos",
                attachPhotosDesc = "Pick quickly from your gallery",
                attachFilesLabel = "Choose files",
                attachFilesDesc = "Documents, archives, or any file type",
                attachFolderLabel = "Pick folder",
                attachFolderDesc = "Pick a folder to add to this batch",
                pasteClipboardLabel = "Paste from clipboard",
                pasteClipboardDesc = "Paste copied photo, file, or text",
                clipboardEmptyNotice = "Clipboard is currently empty.",
                searchChatHint = "Search messages or filenames…",
                searchNoResults = "No matching messages or files.",
                scrollToBottomLabel = "New",
                showMoreLabel = "Show more",
                showLessLabel = "Show less",
                sendLabel = "Send",
                resendLabel = "Resend",
                alwaysAcceptFromPeerLabel = "Always accept from this device",
                connectByIpLabel = "Connect by IP…",
                connectByIpHint = "Enter this device's IP (or IP:port) when on a hotspot or when discovery is blocked.",
                offlineComposerNotice = "This device is offline. Reconnect to send messages and files.",
                todayTemplate = "Today %s",
                yesterdayTemplate = "Yesterday %s",
                dateShortPattern = "d MMM",
                dateLongPattern = "d MMM yyyy",
                etaTemplate = "%s left",
                secondsTemplate = "%d s",
                minutesTemplate = "%d min",
                hoursTemplate = "%d h",
                saveToTemplate = "Save to: %s",
                acceptLabel = "Accept",
                rejectLabel = "Decline",
                cancelTransferLabel = "Cancel transfer",
                secureConnectionLabel = "Encrypted connection",
                securityDetailsLabel = "Security details",
                peerCustomSectionLabel = "For this device",
                autoAcceptPeerLabel = "Auto-accept files",
                autoAcceptPeerHint = "Don't ask again when this device sends files.",
                connectionSectionLabel = "Connection & security",
                deviceIdTemplate = "Device ID: %s",
                copyDeviceIdLabel = "Copy device ID",
                clearPeerHistoryLabel = "Clear history with this device…",
                clearPeerHistoryConfirmTitle = "Clear history with %s?",
                clearPeerHistoryConfirmBody =
                    "All chat messages and transfer logs with this device will be removed. " +
                        "Saved files stay untouched.",
                historyClearedNotice = "History cleared.",
                unpairLabel = "Unpair…",
                unpairConfirmTitle = "Unpair this device?",
                unpairConfirmNamedTitle = "Unpair %s?",
                unpairConfirmBody = "Active links will close immediately and a new 6-digit pairing will be needed.",
                discoverTitle = "Find devices",
                discoverHint = "Tap a device to pair. Paired devices are dimmed.",
                rescanLabel = "Scan again",
                scanningLabel = "Scanning…",
                waitPairingTitle = "Temporary pairing mode",
                waitPairingActiveHint =
                    "Hidden mode is on, but this device is temporarily discoverable while this screen is open.",
                waitPairingInactiveHint =
                    "This device is hidden from unknown devices. Turn on temporarily so others can find and pair.",
                listViewLabel = "List view",
                circleViewLabel = "Circle view",
                youLabel = "You",
                notPairedLabel = "Not paired",
                pairedLabel = "Paired",
                radarEmpty =
                    "No devices found on this network yet. Open ZCL Teleport on the other device or enter an IP.",
                manualAddressButtonLabel = "Connect by IP",
                manualAddressPlaceholder = "Enter IP…",
                manualAddressHint = "Use on a phone hotspot or when the other device doesn't appear. E.g. 192.168.1.5.",
                pairButtonLabel = "Pair",
                localEndpointLabel = "This device address (enter it on the other device)",
                localEndpointEmpty = "No local Wi-Fi address yet",
                pairingTitle = "Pair",
                pairingCompareHint = "Compare the code below with the code on the other device's screen.",
                pairingRequestHint =
                    "Pairing request. Compare the code below with the code on the other device's screen.",
                pairingCodeLabel = "Pairing code",
                pairingPeerTemplate = "Connecting device: “%1\$s” (%3\$s · %2\$s).",
                pairingKnownNameTemplate = "Previously paired as “%1\$s”.",
                pairingRenameTemplate = "Previously paired as “%1\$s”; will rename to “%2\$s”.",
                pairingCountdownTemplate = "%d seconds left to confirm",
                pairingWarningTemplate =
                    "Warning: this device has shown %d pairing codes in the last minute. If you did not start that " +
                        "many pairings yourself, someone may be trying to impersonate a device: tap “Don't match”.",
                pairingWaitingPeer = "Code confirmed. Waiting for the other device to confirm.",
                pairMatchLabel = "Match",
                pairNoMatchLabel = "Don't match",
                sectionGeneral = "General",
                sectionAppearance = "Appearance",
                sectionDevicesPrivacy = "Devices & Privacy",
                sectionAdvanced = "Advanced",
                identityLabel = "This device fingerprint",
                deviceNameLabel = "Device name",
                deviceNameHint =
                    "Every device on the same network sees this name, including unpaired ones. " +
                        "Pick another name if you don't want to reveal yours.",
                stealthLabel = "Hide from unpaired devices",
                stealthHint = "Unknown devices can't find this one; only paired devices can connect.",
                backgroundListenLabel = "Stay online while minimized",
                backgroundListenHint =
                    "Keep this device online for file transfers and pairing while the app stays in Recent Apps; " +
                        "swiping it away finishes active transfers then stops cleanly.",
                backgroundListenTimeoutNotice =
                    "Android paused background receiving due to background time limits. Turn it back on when needed.",
                autoAcceptLabel = "Auto-accept files",
                autoAcceptHint = "Don't ask again when a paired device sends files.",
            ),
        extra =
            UiCopyExtra(
                acceptTimeoutLabel = "Answer timeout",
                acceptTimeoutHint = "A file offer cancels itself if not answered within this time.",
                speedLimitLabel = "Outgoing speed limit",
                speedLimitHint = "Slow down sending so it doesn't take over the Wi-Fi.",
                speedUnlimited = "Unlimited",
                subfolderPerTransferLabel = "Create subfolder per transfer",
                subfolderPerTransferHint =
                    "Group multi-file receives into a folder named after the sender and timestamp.",
                tempRetentionLabel = "Keep partial receives for",
                tempRetentionHint = "Unfinished transfers older than this are cleaned up automatically.",
                daysTemplate = "%d days",
                pendingReceivesLabel = "Incomplete receives",
                pendingReceivesEmpty = "No incomplete receives or leftover temp data.",
                pendingReceivesSummaryTemplate = "%1\$d waiting to resume · %2\$s temp",
                discardPendingLabel = "Clear all",
                clearAllHistoryTitle = "Transfer history",
                clearAllHistoryLabel = "Clear all history…",
                clearAllHistoryHint =
                    "Remove all chat messages and transfer logs from the app. Saved files stay untouched.",
                clearAllHistoryConfirmTitle = "Clear all history?",
                clearAllHistoryConfirmBody =
                    "All chat messages and completed transfer logs will be removed from the app.",
                batteryOptimizationLabel = "Background reliability (Battery)",
                batteryOptimizationHint =
                    "If the phone stops background listening with the screen off, set ZCL Teleport to Unrestricted " +
                        "in battery settings.",
                openBatterySettingsLabel = "Open battery settings",
                licenseLabel = "Open-source license",
                copiedTextTemplate = "Copied %s",
                trustedCountTemplate = "%d device(s)",
                incomingOfferBannerTitle = "%s wants to send files",
                moreFilesTemplate = "+%d more file(s)",
                pairingNotifyTitle = "New pairing request",
                pairingNotifyBodyTemplate = "%1\$s wants to pair. Open the app to compare code %2\$s.",
                transferDoneNotifyTitle = "Finished receiving from %s",
                receiveFolderLabel = "Receive folder",
                defaultFolderValue = "Default (Download/ZCL Teleport)",
                chooseFolderLabel = "Change…",
                resetDefaultLabel = "Reset default",
                themeLabel = "Color mode",
                themeHint = "Choose “Follow system” so ZCL Teleport switches light/dark with your device.",
                themeSystem = "Follow system",
                themeLight = "Light",
                themeDark = "Dark",
                accentLabel = "Accent color",
                accentHint = "Used for main buttons, progress bars and outgoing file bubbles.",
                accentMint = "Mint",
                accentOcean = "Ocean",
                accentViolet = "Violet",
                accentRose = "Rose",
                accentAmber = "Amber",
                accentGraphite = "Graphite",
                languageLabel = "Language",
                languageSystem = "Follow system",
                languageVi = "Tiếng Việt",
                languageEn = "English",
                appVersionLabel = "Version",
                invalidAddressError = "Invalid IPv4 address or port.",
                peerOfflineError = "This device is currently offline.",
                connectingToPeerMsg = "Connecting to device...",
                pairingSuccessMsg = "Paired successfully.",
                pairingFailedMsg = "Pairing failed or was declined.",
                settingsSavedMsg = "Settings saved.",
                settingsSaveError = "Could not save settings. Please try again.",
                startNodeError = "Could not start local network connection. Check Wi-Fi and try again.",
                genericActionError = "Action couldn't be completed. Please try again.",
                shareItemsCountTemplate = "%d item(s)",
                folderPermissionError = "Could not persist write permission for the selected folder.",
                sharePermissionError = "Read permission for the selected file or folder has expired.",
                shareUnknownSizeError = "Could not determine source file size: %s",
                shareTooManyFilesError = "Exceeds the limit of %d files per transfer.",
                startupErrorTitle = "Unable to initialize app data",
                startupIdentityErrorBody =
                    "The device identity or key store entry is unreadable. " +
                        "Resetting identity creates a new fingerprint and requires re-pairing.",
                startupTrustErrorBody =
                    "The saved paired-devices list is corrupted. " +
                        "Resetting it clears old pairings so the app can start cleanly.",
                startupGenericErrorBody = "Failed to start local node: %s",
                startupResetAction = "Reset corrupted data and retry",
                startupRetryAction = "Retry",
                statusQueued = "Queued",
                statusWaitingPeer = "Waiting for answer",
                statusWaitingYou = "Waiting for your answer",
                statusSending = "Sending",
                statusReceiving = "Receiving",
                statusVerifying = "Verifying…",
                statusSaving = "Saving file…",
                statusReconnecting = "Reconnecting…",
                statusSent = "Completed",
                statusSaved = "Completed",
                statusRejected = "Declined",
                statusCancelled = "Cancelled",
                statusFailed = "Failed",
                previewSentTemplate = "Sent %s",
                previewReceivedTemplate = "Received %s",
                fileCountTemplate = "%d file(s)",
                statusPaused = "Paused",
                pauseLabel = "Pause",
                resumeLabel = "Resume",
                attachCameraLabel = "Take photo",
                attachCameraDesc = "Capture a photo and add it to this batch",
                pushClipboardLabel = "Send clipboard",
                pushClipboardDesc = "Push copied text or image directly to this device",
                clipboardSentNotice = "Clipboard sent.",
                clipboardReceivedNoticeTemplate = "Received clipboard from %s.",
                queuedOfflineHint = "Device is offline — messages and files will queue and send once back online.",
                msgQueuedLabel = "Queued",
                qrScanTitle = "Scan QR code",
                qrScanButtonLabel = "Scan QR",
                qrScanHint = "Align a pairing QR code or Web LAN Hub link inside the frame.",
                qrCameraPermissionTitle = "Camera permission needed",
                qrCameraPermissionHint = "Allow camera access to scan local network QR codes.",
                qrGrantPermissionLabel = "Allow camera",
                qrOpeningWebHint = "Opening Web LAN Hub link in browser…",
                filterDevicesHint = "Filter paired devices…",
                multiSendStartLabel = "Select multiple",
                multiSendConfirmTemplate = "Send to %d devices",
                pinPeerLabel = "Pin to top",
                pinPeerHint = "Always keep this device at the top of the home list.",
                nicknameLabel = "Local nickname",
                nicknameHint = "Custom display name on this device (leave blank for original name).",
                clipboardSyncPeerLabel = "Sync clipboard",
                clipboardSyncPeerHint = "Automatically receive text and images from this device's clipboard.",
                peerReceiveFolderLabel = "Custom receive folder",
                peerReceiveFolderDefault = "Follow default receive folder",
                visibleLabel = "Visible on local network",
                visibleHint = "Allow devices on the same Wi-Fi to discover this device.",
                deltaSyncLabel = "Smart Delta sync",
                deltaSyncHint = "Only transmit changed blocks when sending an updated file with the same name.",
                receiptsTitle = "Signed receipts",
                receiptsHint = "Inspect and verify signed receipts for completed transfers.",
                receiptsOpenLabel = "View receipts",
                receiptsEmptyHint = "No signed receipts saved yet.",
                verifyReceiptFileLabel = "Verify file…",
                receiptVerifiedTrustedStatus = "Valid signature · Trusted signer",
                receiptVerifiedUnknownStatus = "Valid signature · Unknown signer",
                receiptInvalidStatus = "Invalid receipt",
                exportLogsLabel = "Export diagnostic log",
                exportLogsHint = "Save connection and transfer diagnostics (excludes chat text and clipboard).",
                exportLogsSuccessNotice = "Diagnostic log exported.",
                exportLogsErrorNotice = "Could not write diagnostic log.",
                issuesTitle = "Feedback & issues",
                issuesHint =
                    "Open GitHub Issues in your browser to send feedback or report a bug " +
                        "(you can attach the exported log file above).",
                issuesOpenLabel = "Open issues page…",
                issuesLaunchErrorTemplate = "Couldn't open the browser. Please visit manually: %s",
                cameraCaptureError = "Could not launch camera to take photo.",
                cameraPermissionDeniedNotice = "Camera permission is required to take photos.",
                addMoreFilesLabel = "Add more photos or files",
                removeAttachmentLabel = "Remove from batch",
                errIdentityMismatch =
                    "The other device's certificate changed! " +
                        "Unpair and pair again with a 6-digit code if it was reinstalled.",
                errPeerRejectedTrust = "The other device unpaired you. Pair again with a 6-digit code.",
                errProtocolVersionMismatch = "ZCL Teleport versions are incompatible. Please update both devices.",
                errWifiIsolation =
                    "Could not reach the other device. " +
                        "Check that both share the same Wi-Fi and AP Isolation is disabled.",
                isEnglish = true,
                fileDetailsLabel = "File details",
                sharedMediaSectionTitle = "Shared media & files",
                sharedTabPhotos = "Photos",
                sharedTabFiles = "Files",
                sharedTabLinks = "Links",
                noSharedPhotosHint = "No shared photos yet.",
                noSharedFilesHint = "No shared files yet.",
                noSharedLinksHint = "No shared links yet.",
            ),
    )

/** Chọn bộ chuỗi giao diện tương ứng với mã ngôn ngữ [language]. */
fun copyForLanguage(language: String): UiCopy =
    if (AppSettings.resolvedLanguage(language) == AppSettings.LANG_EN) EnglishCopy else VietnameseCopy
