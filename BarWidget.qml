import QtQuick
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "madn.omachroma"
  property bool opened: false
  property bool popoutSwitchClosing: false
  readonly property var engine: bar && bar.shell ? bar.shell.serviceFor(moduleName) : null
  function open() { opened = true }
  function close() { opened = false }
  function toggle() { opened = !opened }
  implicitWidth: vertical ? barSize : icon.implicitWidth
  implicitHeight: vertical ? icon.implicitHeight : barSize

  BarIconButton {
    id: icon
    anchors.fill: parent
    bar: root.bar
    text: "󰏘"
    tooltipText: "Omachroma"
    useActiveColor: false
    foreground: Commons.Color.accent
    onPressed: root.toggle()
  }

  KeyboardPanel {
    id: popup
    anchorItem: icon
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: keys
    contentWidth: fittedContentWidth(Style.space(420))
    contentHeight: fittedContentHeight(Style.space(570))

    PanelKeyCatcher {
      id: keys
      anchors.fill: parent
      blocked: loader.item ? loader.item.editing : false
      onCloseRequested: root.close()
      onMoveRequested: (dx, dy) => { if (loader.item) loader.item.navigate(dx, dy) }
      onTabRequested: direction => { if (loader.item) loader.item.navigate(direction, 0) }
      Loader {
        id: loader
        anchors.fill: parent
        property bool requested: false
        active: root.opened || requested
        source: "Panel.qml"
        onLoaded: { requested = true; item.widget = root }
      }
    }
  }
}
