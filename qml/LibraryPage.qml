import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as C

Flickable {
    id: page
    required property var app
    property bool active: false
    clip: true
    contentWidth: width
    contentHeight: col.implicitHeight + 56
    boundsBehavior: Flickable.StopAtBounds
    C.ScrollBar.vertical: C.ScrollBar { }

    readonly property int gap: 16
    readonly property int cols: Math.max(1, Math.floor((width - 64 + gap) / (240 + gap)))
    readonly property real cardW: (width - 64 - gap * (cols - 1)) / cols

    ColumnLayout {
        id: col
        x: 32; y: 20
        width: page.width - 64
        spacing: 14

        PageHeader {
            Layout.fillWidth: true
            title: "Library"
            subtitle: "Pick a game or an app to build its NSP"
        }

        Item { Layout.preferredHeight: 6 }

        // 1.2.0: Games and Apps (homebrew apps built as standalone NSPs) on top tabs. The tab lives on the window, so
        // coming back from a game or an app lands on the same tab. Switching replays the cards' staggered entrance.
        readonly property var tabs: [ { kind: "game", title: "Games", hint: "Built from your own copy of the game." },
                                      { kind: "app", title: "Apps", hint: "Homebrew apps as standalone NSPs. No game files needed." } ]
        readonly property var shown: page.app.library.filter(function (g) { return (g.kind || "game") === col.tabs[page.app.libraryTab].kind })

        TabBar {
            Layout.fillWidth: true
            model: col.tabs.map(function (t) {
                var n = page.app.library.filter(function (g) { return (g.kind || "game") === t.kind }).length
                return n ? t.title + "  " + n : t.title
            })
            currentIndex: page.app.libraryTab
            onSelected: function (i) { page.app.libraryTab = i }
        }

        Text {
            text: col.tabs[page.app.libraryTab].hint
            color: Theme.textDim; font.family: Theme.font; font.pixelSize: 13
        }

        Flow {
            Layout.fillWidth: true
            spacing: page.gap
            Repeater {
                model: col.shown
                delegate: GameCard {
                    required property var modelData
                    required property int index
                    game: modelData
                    width: page.cardW
                    revealOn: page.active
                    order: index
                    onOpened: page.app.openGame(modelData.id)
                }
            }
        }

        Text {
            visible: page.app.library.length > 0 && col.shown.length === 0
            text: page.app.libraryTab === 1 ? "No apps yet." : "No games yet."
            color: Theme.textDim; font.family: Theme.font; font.pixelSize: 14
        }

        Text {
            visible: page.app.library.length === 0
            text: "No games yet. Add a port folder to " + (page.app.settingsState.home || "") + "\\ports."
            color: Theme.textDim; font.family: Theme.font; font.pixelSize: 14
        }
    }
}
