# Renders docs/demo.gif. Needs https://github.com/charmbracelet/vhs and the fake
# Jenkins running: python3 demo/fake_jenkins.py &   Then: vhs demo/jensher.tape
Output docs/demo.gif
Set Shell "bash"
Set FontSize 15
Set Width 1000
Set Height 640
Set Padding 18
Set Theme "Catppuccin Mocha"
Set TypingSpeed 40ms

Hide
Type "export JSH_DEMO=$(mktemp -d) && python3 demo/demo.py setup $JSH_DEMO >/dev/null && clear"
Enter
Show
Type "python3 demo/demo.py replay $JSH_DEMO"
Sleep 300ms
Hide
Enter
Show
Sleep 15s
