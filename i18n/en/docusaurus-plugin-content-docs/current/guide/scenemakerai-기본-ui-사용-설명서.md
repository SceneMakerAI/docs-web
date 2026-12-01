---
title: "SceneMakerAI Basic UI User Guide"
sidebar_position: 4
slug: "4"
last_update:
  date: 2026-12-01
---

SceneMaker is a **tool that finds and collects specific scenes from broadcast videos using just a single sentence**.  
This document is a **quick start guide** for first-time users. For detailed explanations of each menu, please refer to the following document.

URL: [http://192.168.0.209:3000](http://192.168.0.209:3000/)

---

### 1. 3 Things to Know

| Concept | In simple terms | Example |
| --- | --- | --- |
| **Group** | A folder that contains videos | SBS drama “Manager Kim” |
| **Video** | A single episode or game within a group | “Manager Kim” Episode 01, Episode 02, etc. |
| **Compilation** | A collection of selected scenes | “Scenes where Manager Kim smiles” → 3 clips |

:::info
💡 **Usage Flow:** Select a group → **Make a new query** or **View existing results**
:::

---

### 2. Select a Group

1. Click **Home** in the left menu
2. Click the desired group under **Groups Available for Compilation** (e.g., **SBS Manager Kim Drama**)
   - Groups that appear faded are still being analyzed and cannot be used yet

:::note
📸 Home_Group Selection

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-00.png)

:::

Once you open a group, there are two actions you can take.

- **A. View existing results** → Step 3 below
- **B. Run a new query** → Step 4 below

---

### 3. View Existing Results

1. Click the **Schedule** tab on the group screen
2. All **results created by you and others in this group** will appear → Click the item you want to view
3. On the results screen, you can play back the compiled clips right away
   - If you’re not satisfied, click **Re-edit** in the top right corner

:::note
📸 ① Edit tab ② Result item)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-01.png)

:::

---

### 4. Create a New Query

1. Click **Create Compilation** in the top right corner of the group screen
2. Select **Target Videos** (Select **All** to include everything)
3. Select a **Compilation Type** (see table below)
4. Enter the desired scenes as a sentence in the **What to Collect** field
   - Example: `김부장이 기뻐서 웃는 장면 5개`

   - Specify the duration within the sentence ("5 items," "10 minutes," "45 seconds")

5. Click **Start Compilation** → Results are usually available within **2–5 minutes**

:::note
📸 ① All ② Query input field ③ Start Compilation)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-02.png)

:::

#### What are the differences between the compilation types?

| Type | When to Use | Example |
| --- | --- | --- |
| **Free-form** | When freely searching for specific scenes using sentences (Choose this if you’re unsure) | “The scene where the two characters first meet” |
| **Compilation** | When grouping scenes by a specific theme | Character highlights, plot summaries (binge-watching guides) |
| **Remix / Short-Form** | When creating short, impactful videos | 45-second trailers, teasers |
| **Advertising** | When finding segments suitable for ads | "3 segments suitable for alcohol ads" |

#### Collections

This feature lets you group scenes by theme. Tap the tab, select one of the three options below, and fill in the fields that appear. (**\*** indicates required fields)

:::note
📸 ① "Collections" tab ② "Character Highlights")

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-03.png)

:::

| Type | What to Create | Options |
| --- | --- | --- |
| **Binge-Watching Guide** | A summary that follows the episode plots in order (if you select only one episode, it’s an episode summary) | • **Prompt**: Desired story (e.g., “Plot of Manager Kim and Kim Min-ji”)<br>• **Structure\***: Concise summary of the entire story with no omissions / Key events only, presented in cause→effect order<br>• **Total Runtime**: In minutes; leave blank for no limit |
| **Character Highlights** | Scenes centered on selected characters only | • **Characters\***: Select from the list (multiple allowed; enter manually if none available)<br>• **Location**: e.g., Manager Kim’s house, underground parking garage<br>• **Action/Situation**: e.g., fight, confession, drinking party<br>• **Number of Scenes per Episode**<br>• **Total Running Time** |
| **Emotional Monitor** | A collection of scenes where one emotion is most prominent | • **Emotion\***: Moving / Sad / Thrilling / Tense / Funny / Angry / Cathartic<br>• **Character**: Narrow down to a specific character<br>• **Number of Scenes**<br>• **Total Running Time** |

#### Remix / Short-Form

This is a compilation designed to create short, impactful videos (such as previews or teasers). Unlike the “Compilation” option, it is created by specifying <strong>the length of each individual clip and the total runtime (in seconds)</strong>.

:::note
📸 ① Remix/Short-Form tab ② Trailer)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-04.png)

:::

| Type | What it creates | Options |
| --- | --- | --- |
| **Trailer** | A preview that condenses the plot and key appeal | • **Prompt**: Scenes and moods you want to include (e.g., “A teaser that piques curiosity with a fight scene and tearful moments”)<br>• **Cut (Scene) Length\***: Seconds per scene (default 7 seconds)<br>• **Total Length\***: Total seconds (default 60 seconds) |
| **Main Character Short-Form** | A teaser that strings together one shot per event from the selected character’s story | • **Prompt**: e.g., “With a scene of a bright smile”<br>• **Main Character\***: Select a character (if multiple, they will be combined)<br>• **Shot Length\*** / **Total Length\*** |

:::info
💡 The list of characters and locations is automatically generated by AI analyzing the video. If you can’t find the name you’re looking for, click **+More** or enter it manually.
:::

:::tip
🎬 **Multiple videos at once:** You can create “Compilations,” “Remixes,” or “Short-form” videos by **selecting multiple episodes together**.  
Example) From all episodes 1–10 of *Manager Kim*: “Manager Kim action scenes, 1 per episode”  
⚠️ **You cannot select multiple baseball games at once.** Please select one game at a time.
:::

:::warning
⚠️ **What if you see “No scenes matching the criteria”?** Broaden your search query or add more source videos, then **re-compile** the playlist.
:::

---

### 5. Uploading Videos

There are **two ways** to upload videos.

- **Uploading a series/season for the first time** → 5-1. Upload by creating a new group
- **Adding episodes to an existing group** → 5-2. Upload to an existing group

#### 5-1. Uploading by Creating a New Group

1. Click **Upload** in the left menu
2. ① Select **Create New Group**
3. ② Select **Category**
   - **Baseball**: Group of games (by series or season)

   - **Drama**: Group of episodes (per drama)

4. ③ Enter the **Group Name** (e.g., drama title)
5. ④ Enter the **Video Title** (e.g., `01화`) and select the **Broadcast Year**
6. ⑤ Drag and drop or click to select a file (mp4 · mov · ts, **one at a time**)
7. ⑥ Click **Register and Upload**

:::note
📸 Upload → New Group

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-05.png)

:::

#### 5-2. Uploading to an Existing Group

1. Click **Upload** in the left menu
2. ① Select **Add to Existing Group**
3. ② Select the group you want to upload to from the **Groups** list (e.g., SBS Manager Kim’s Drama)
4. ③ Enter the **Video Title** (e.g., `11화`) and select the **Broadcast Year**
5. ④ Select a file
6. ⑤ Click **Register and Upload**

:::note
📸 Upload → Existing Group

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-06.png)

:::

:::info
💡 You can also upload content using the same method by clicking the **Add Video** button in the upper-right corner of the group screen.
:::

#### What happens after uploading?

- Once the upload is complete, **AI analysis will start automatically**.
- You can only schedule episodes after the analysis is complete. Check the progress under **Tasks** in the left menu.

:::warning
<div class="notion-callout-icon">⚠️</div>

- **Do not leave the screen** while uploading. If you do, you’ll have to start over from the beginning.
- Upload **one video at a time**. For multiple episodes, repeat this process for each one.
:::

---

