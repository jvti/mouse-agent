// The D-Bus interface between the extension and the service (daemon/shell_bus.py).

export const IFACE_XML = `
<node>
  <interface name="org.mouseagent.Shell">
    <method name="GetDisplay">
      <arg type="i" direction="in" name="box"/>
      <arg type="i" direction="out" name="x"/>
      <arg type="i" direction="out" name="y"/>
      <arg type="i" direction="out" name="width"/>
      <arg type="i" direction="out" name="height"/>
      <arg type="i" direction="out" name="stage_width"/>
      <arg type="i" direction="out" name="stage_height"/>
    </method>
    <method name="Screenshot">
      <arg type="s" direction="in" name="path"/>
    </method>
    <method name="PointerPosition">
      <arg type="i" direction="out" name="x"/>
      <arg type="i" direction="out" name="y"/>
    </method>
    <method name="MoveTo">
      <arg type="d" direction="in" name="x"/>
      <arg type="d" direction="in" name="y"/>
    </method>
    <method name="Button">
      <arg type="u" direction="in" name="button"/>
      <arg type="b" direction="in" name="pressed"/>
    </method>
    <method name="Click">
      <arg type="u" direction="in" name="button"/>
      <arg type="u" direction="in" name="count"/>
    </method>
    <method name="Scroll">
      <arg type="s" direction="in" name="direction"/>
      <arg type="u" direction="in" name="amount"/>
    </method>
    <method name="Key">
      <arg type="s" direction="in" name="combo"/>
      <arg type="s" direction="in" name="mode"/>
    </method>
    <method name="TypeText">
      <arg type="s" direction="in" name="text"/>
    </method>
    <method name="ListWindows">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="ActivateWindow">
      <arg type="s" direction="in" name="id"/>
    </method>
    <method name="WindowAction">
      <arg type="s" direction="in" name="id"/>
      <arg type="s" direction="in" name="action"/>
      <arg type="ai" direction="in" name="geometry"/>
    </method>
    <method name="GetClipboard">
      <arg type="s" direction="out" name="text"/>
    </method>
    <method name="SetClipboard">
      <arg type="s" direction="in" name="text"/>
    </method>
    <method name="VoiceResult">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="text"/>
      <arg type="s" direction="in" name="error"/>
      <arg type="b" direction="in" name="send"/>
    </method>
    <method name="Offer">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="question"/>
    </method>
    <method name="SetStatus">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="text"/>
    </method>
    <method name="Finish">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="message"/>
    </method>
    <method name="Confirm">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="question"/>
    </method>
    <method name="Ask">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="question"/>
      <arg type="s" direction="in" name="command"/>
    </method>
    <method name="FinishWithOutput">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="message"/>
      <arg type="s" direction="in" name="output"/>
    </method>
    <method name="Appear">
      <arg type="s" direction="in" name="text"/>
      <arg type="s" direction="in" name="mood"/>
      <arg type="i" direction="in" name="seconds"/>
    </method>
    <method name="Vanish"/>
    <method name="SetLoading">
      <arg type="s" direction="in" name="text"/>
      <arg type="b" direction="in" name="done"/>
    </method>
    <method name="SetMood">
      <arg type="s" direction="in" name="mood"/>
    </method>
    <method name="GetFocus">
      <arg type="s" direction="out" name="json"/>
    </method>
    <method name="SetModels">
      <arg type="i" direction="in" name="box"/>
      <arg type="as" direction="in" name="names"/>
      <arg type="s" direction="in" name="current"/>
    </method>
    <method name="SetUsage">
      <arg type="i" direction="in" name="box"/>
      <arg type="s" direction="in" name="text"/>
      <arg type="b" direction="in" name="high"/>
    </method>
    <signal name="Command">
      <arg type="i" name="box"/>
      <arg type="s" name="text"/>
    </signal>
    <signal name="SetModel">
      <arg type="i" name="box"/>
      <arg type="s" name="name"/>
    </signal>
    <signal name="OfferAnswer">
      <arg type="i" name="box"/>
      <arg type="b" name="yes"/>
    </signal>
    <signal name="VoiceStart">
      <arg type="i" name="box"/>
    </signal>
    <signal name="VoiceStop"/>
    <signal name="SessionStarted">
      <arg type="i" name="box"/>
      <arg type="s" name="said"/>
    </signal>
    <signal name="SessionEnded">
      <arg type="i" name="box"/>
    </signal>
  </interface>
</node>`;
