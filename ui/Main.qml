import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "components"

ApplicationWindow {
    id: win
    visible: true
    width: 1180
    height: 760
    minimumWidth: 860
    minimumHeight: 560
    title: "NOVA"
    color: Theme.bg

    readonly property var pages: [
        { name: "Home", src: "pages/Home.qml" },
        { name: "Notes", src: "pages/Notes.qml" },
        { name: "Projects", src: "pages/Projects.qml" },
        { name: "Workflows", src: "pages/Workflows.qml" },
        { name: "Meeting", src: "pages/Meeting.qml" }
    ]
    property int current: 1

    Connections {
        target: notesModel
        function onError(msg) { toast.show(msg) }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            Layout.preferredWidth: 220
            Layout.fillHeight: true
            color: Theme.surface
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.border }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 4
                Text {
                    text: "NOVA"
                    color: Theme.text
                    font.pixelSize: 24
                    font.bold: true
                    font.letterSpacing: 4
                    Layout.bottomMargin: 24
                    Layout.leftMargin: 8
                }
                Repeater {
                    model: win.pages
                    SidebarItem {
                        Layout.fillWidth: true
                        label: modelData.name
                        active: win.current === index
                        onClicked: win.current = index
                    }
                }
                Item { Layout.fillHeight: true }
                Text { text: "local-first · no cloud"; color: Theme.muted; font.pixelSize: Theme.fontSmall
                       Layout.leftMargin: 8 }
            }
        }

        Loader {
            id: page
            Layout.fillWidth: true
            Layout.fillHeight: true
            source: win.pages[win.current].src
            onLoaded: fade.restart()
            NumberAnimation { id: fade; target: page; property: "opacity"; from: 0; to: 1; duration: Theme.page }
        }
    }

    Toast { id: toast; anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 24 }
}
