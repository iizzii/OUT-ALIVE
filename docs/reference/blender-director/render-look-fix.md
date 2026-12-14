# Render, look, fix

Claude cannot see the scene it built until it renders a frame and looks at it. So after every change:
render a few stills, open them, list what is wrong, and only then edit. These are the real faults from
building the example Short, in the order they were found.

| What you see | Cause | Fix |
|---|---|---|
| Round things look like cut gems | flat shading | smooth shading by angle (toybox does it) |
| The hero colour looks muddy | too dark, too rough | brighter colour, roughness about 0.55 |
| Everything sits in the bottom of the frame | camera too high and far | lower, closer camera; check headroom |
| A lamp is a white block lighting nothing | glow only, no light | add a point light at the lamp and key it on |
| A cube's corner sinks into the floor when it looks up | cubes turn round their middle | less tilt and lift it (`pose()` does it) |
| A prop hides the hero in the opening shot | placed in front of the camera path | move it behind, or start the camera closer |
| Lightning turns the frame white | flash too strong | flash power 4 or less |
| Eyes on a glowing object look like pinholes | white on white | darker, warmer glow and bigger pupils |
| Dawn looks murky | not enough light after the storm | double the world light, raise the fill |
| Storm sea is black, waves don't read | too little light on it | lighter sea colour and more fill |
| Splash balls render black | unlit in a dark scene | give foam a faint glow |
| A light beam looks like flat cardboard | transparent cones don't read in this look | cut it. Twice tried, twice failed |
| Captions cover the hero | default position | move them lower (about 75 percent down) |

What simple shapes can't do well: light beams, smoke, water spray, fire, realistic people. Leave them out.
