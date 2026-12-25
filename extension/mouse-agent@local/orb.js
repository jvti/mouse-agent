// Mouse Agent itself: the orb. Its face and its movements are plugins (looks.js).

import GLib from 'gi://GLib';
import St from 'gi://St';

const FRAME_MS = 50; // 20 frames a second: smooth enough, and light on the compositor

export class AgentOrb {
    constructor(size, looks) {
        this._size = size;
        this._looks = looks;
        this._mood = 'idle';
        this._posed = false;
        this._start = GLib.get_monotonic_time();
        this.actor = new St.Bin({reactive: false, width: size, height: size});
        this._area = new St.DrawingArea({width: size, height: size});
        this._area.connect('repaint', area => {
            const cr = area.get_context();
            looks.paintFace(cr, ...area.get_surface_size(), this._seconds(), this._mood);
            cr.$dispose();
        });
        this.actor.set_child(this._area);
        this.actor.set_pivot_point(0.5, 0.5);
        this.dress();
        this._tick = GLib.timeout_add(GLib.PRIORITY_DEFAULT, FRAME_MS, () => {
            this._step();
            return GLib.SOURCE_CONTINUE;
        });
        this.actor.connect('destroy', () => {
            if (this._tick)
                GLib.source_remove(this._tick);
            this._tick = 0;
        });
    }

    _seconds() {
        return (GLib.get_monotonic_time() - this._start) / 1e6;
    }

    setMood(mood) {
        if (mood === this._mood)
            return;
        this._mood = mood;
        this.dress();
    }

    // The light around it; again when another face was chosen.
    dress() {
        const s = this._size;
        this.actor.style = `border-radius: ${s / 2}px; ` +
            `box-shadow: 0 0 ${Math.round(s * 0.55)}px ${Math.round(s * 0.1)}px rgba(${this._looks.glow(this._mood)}, 0.5);`;
    }

    // At rest, turned (pose.turn, degrees) and faded (pose.opacity) for an act; null: its mood moves it again.
    pose(pose) {
        if (!pose && !this._posed)
            return;
        this._posed = !!pose;
        this.actor.translation_y = 0;
        this.actor.set_scale(this._looks.body.size, this._looks.body.size);
        this.actor.rotation_angle_z = pose?.turn ?? 0;
        this.actor.opacity = Math.round(255 * (pose?.opacity ?? 1));
    }

    _step() {
        if (!this._posed) {
            const {scale, dy} = this._looks.move(this._mood, this._seconds(), this._size);
            this.actor.set_scale(scale, scale);
            this.actor.translation_y = dy;
        }
        this._area.queue_repaint();
    }
}
