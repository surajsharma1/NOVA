import QtQuick
import ".."

Rectangle {
    id: item
    property string label
    property bool active: false
    signal clicked()

    height: 44
    radius: Theme.radiusBtn
    color: active ? Theme.accentSoft : (mouse.containsMouse ? Theme.raised : "transparent")
    Behavior on color { ColorAnimation { duration: Theme.fast } }

    Rectangle {
        width: 3; height: 20; radius: 2
        anchors.verticalCenter: parent.verticalCenter
        color: Theme.accent
        opacity: item.active ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.fast } }
    }
    Text {
        anchors.verticalCenter: parent.verticalCenter
        x: 20
        text: item.label
        font.pixelSize: 15
        font.bold: item.active
        color: item.active ? Theme.text : Theme.muted
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: item.clicked()
    }
}
