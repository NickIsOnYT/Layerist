- A (visually) simple python gui program that allows you to layer images (no gradients, no gradients. VISUALLY SIMPLE)
- Only add flavour text when explaining something is necessary 
- Settings stored in AppData

### Animations GUI
- Add animations as a single layer via a separate window popup that allows you to import multiple images
- Change their sort order
- Choose the FPS (with an option for milliseconds).
- Preview animation (with custom background colour option)
- Allows you to add sprite sheet animations (separate from regular sprite sheets)
- Swap between the regular ui and the sprite sheet animation ui via tabs

#### Sprite Sheet Animation
- Select column and width size (with option to select each animation frame manually)
- See a preview of the column and width lines and a single frame (to see if it's cut off)
- Manual frame selection allows you to add a frame then clicking on edit frame allows you to box select the frame (rinse and repeat for multiple frames). Also allow box select pixel width/height adjustment

### GUI
- The middle is used for the image.
- There will be a toolbar at the top. (see toolbar section)
- The right section will be the layering gui. (see layering gui section)
- Collapsible left panel that allows you to select a folder and preview all images in said folder (with sub folders collapsed at the top)

### Toolbar
#### Files
- Open an xml, create a new canvas (opens the new canvas as a separate process)
- Export current layers as an xml
- Export the image as gif, mp4, png (with a popup window that lets you choose what frame to export for png, and export settings for all 3)

#### Edit
- Choose background colour
- Change canvas size/resolution
- Select the scaling mode (image interpolation)
- Settings (see settings section for details)

#### Add
- Add layer
- Add animation
- Add folder
- Add sprite sheet (see sprite sheet section)

### Settings
#### General tab
- Dark/Light mode toggle
- Enable layer alignment snapping (like Photoshop)
- Disable left panel

#### Keybinds tab (with editable keybinds)
- CTRL+S = Saving
- CTRL+Z = Undo
- Arrow Keys = Move layer by 1 pixel
- ETC
- Save presets

#### Defaults
- Default "new canvas" settings
- Add specified layers/folders on new canvas
- Default "add animation" settings
- Save presets

### Layering GUI
- The top of it will have 3 button icons to add a layer (brings up file picker), add an animated layer, and add a folder.
- Below that will be the layers.
- Right-clicking on a layer will allow you to copy the layer or edit the layer (see editing the layer/folder section).
- Right-clicking on empty space or a small empty square in the bottom left of the layering gui will allow you to paste the copied layer as a separate copy of it.
- Folders will allow you to drag and drop layers into it.
- Layers and folders can be renamed via double clicking their name or via the edit menu

#### Editing the layer/folder
- Rename layer/folder
- Locking the layer/folder (cannot move the layer's layering or move the layer position)
- Blending mode
- Opacity slider
- Allows you to disable and enable specific colour channels (red, green, blue)
- Preview toggle (works like Photoshop's preview toggle)

### Sprite Sheet
- Allows you to separate sprites in a single image via both a lasso select tool and a polygonal select tool. these separated sprites appear as separate layers.