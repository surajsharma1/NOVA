import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."

Popup {
    id: dlg
    property string title: "Are you sure?"
    property string message: ""
    property string confirmText: "Delete"
    signal confirmed()

    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    padding: 24
    width: 380
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    Overlay.modal: Rectangle { color: "#99000000" }
    background: Rectangle {
        radius: Theme.radiusCard
        color: Theme.surface
        border.color: Theme.border
    }
    contentItem: ColumnLayout {
        spacing: 16
        Text { text: dlg.title; color: Theme.text; font.pixelSize: 18; font.bold: true }
        Text {
            text: dlg.message; color: Theme.muted; font.pixelSize: Theme.fontBody
            wrapMode: Text.Wrap; Layout.fillWidth: true
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: 8
            NButton { text: "Cancel"; onClicked: dlg.close() }
            NButton { text: dlg.confirmText; kind: "danger"; onClicked: { dlg.close(); dlg.confirmed() } }
        }
    }
}
