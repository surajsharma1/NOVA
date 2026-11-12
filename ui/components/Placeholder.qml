import QtQuick
import ".."

Item {
    property string title
    property string note
    Column {
        anchors.centerIn: parent
        spacing: 8
        Text { text: title; color: Theme.text; font.pixelSize: Theme.fontTitle; font.bold: true
               anchors.horizontalCenter: parent.horizontalCenter }
        Text { text: note; color: Theme.muted; font.pixelSize: Theme.fontBody
               anchors.horizontalCenter: parent.horizontalCenter }
    }
}
