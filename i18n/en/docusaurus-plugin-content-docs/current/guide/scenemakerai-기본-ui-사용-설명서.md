---
title: "SceneMakerAI Basic UI User Guide"
sidebar_position: 4
slug: "4"
last_update:
  date: 2026-12-01
---

SceneMaker is a **tool that finds and collects specific scenes from broadcast videos with just one line of text**.  
This document is a **quick start guide** for first-time users. For detailed explanations of each menu, please refer to the following document.

URL: [http://192.168.0.209:3000](http://192.168.0.209:3000/)

---

### 1. 3 Things to Know

| Concept | In simple terms | Example |
| --- | --- | --- |
| **Group** | A folder that contains videos | SBS “Manager Kim” drama |
| **Video** | A single episode or game within a group | “Manager Kim” Episode 01, Episode 02 … |
| **Compilation** | A collection of selected scenes | “Scenes where Manager Kim smiles” → 3 clips |

:::info
💡 **Usage Flow:** Select a group → **Make a new query** or **View existing results**
:::

---

### 2. Select a Group

1. Click **Home** in the left menu
2. Click the desired group under **Groups Available for Compilation** (e.g., **SBS Manager Kim Drama**)
   - Groups that appear grayed out are still being analyzed and cannot be used yet

:::note
📸 (Image: SM01_Home_GroupSelection.png)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-00.png)

:::

Once you open a group, there are two actions you can take.

- **A. View existing results** → Step 3 below
- **B. Run a new query** → Step 4 below

---

### 3. View existing results

1. Click the **Schedule** tab on the group screen
2. All results created by **you and others in this group** will be displayed → Click the item you want to view
3. On the results screen, you can play back the collected clips right away
   - If you’re not satisfied, click **Re-edit** in the top right corner

:::note
📸 (Image: SM02_View_Existing_Results.png — ① Edit tab ② Result item)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-01.png)

:::

---

### 4. Make a New Query

1. Click **Create Compilation** in the top-right corner of the group screen
2. Select **Target Videos** (Select **All** to include everything)
3. Select a **Compilation Type** (see table below)
4. Enter the desired scenes as a sentence in the **What to Collect** field
   - Example: `김부장이 기뻐서 웃는 장면 5개`

   - Specify the duration within the sentence ("5 items," "10 minutes," "45 seconds")

5. Click **Start Compilation** → Results are usually available in **2–5 minutes**

:::note
📸 (Image: SM03_NewCompilation.png — ① All ② Query input field ③ Start Compilation)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-02.png)

:::

#### What are the differences between the scheduling types?

| Type | When to Use | Example |
| --- | --- | --- |
| **Free-form** | When searching for specific scenes using free-form descriptions (Choose this if you’re unsure) | "The scene where the two characters first meet" |
| **Compilation** | When grouping scenes by a specific theme | Character highlights, plot summaries (binge-watching guides) |
| **Remix / Short-Form** | When creating short, impactful videos | 45-second trailers, teasers |
| **Advertisement** | When finding segments suitable for ads | "3 segments suitable for alcohol ads" |

#### Collections

This feature lets you group scenes by theme. Tap the tab, select one of the three options below, and fill in the fields that appear. (Fields marked with ***** are required)

:::note
📸 (Image: SM04_Compilation_Character_Highlights.png — ① Compilation tab ② Character Highlights)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-03.png)

:::

| Type | What to Create | Options |
| --- | --- | --- |
| **Binge-Watching Guide** | A summary that follows the episode plots in order (if you select only Episode 1, it will be a summary of that episode) |   • **Prompt**: Desired story (e.g., “Plot of Manager Kim and Kim Min-ji”)   • **Structure*** : Concise summary of the entire story with no omissions / Key events only, presented in cause→effect order   • **Total Runtime** : In minutes; leave blank for no limit |
| **Character Highlights** | Scenes centered on the selected characters only |   • **Character*** : Select from the list (multiple selections allowed; enter manually if not listed)   • **Location** : e.g., Manager Kim’s house, underground parking garage   • **Actions/Situations**: e.g., fight, confession, drinking party   • **Number of Scenes per Episode**   • **Total Running Time** |
| **Emotional Focus** | Collection of scenes where a single emotion is most intense |   • **Emotion***: Moving / Sad / Exciting / Tense / Funny / Angry / Cathartic   • **Characters**: Narrow down to specific characters   • **Number of Scenes**   • **Total Running Time** |

#### Remix / Short-Form

This is a compilation format for creating short, impactful videos (such as previews and teasers). Unlike the “Compilation” format, it is created by specifying **the length of each cut and the total runtime (in seconds)**.

:::note
📸 (Image: SM05_Short-Form_Trailer.png — ① Remix/Short-Form tab ② Trailer)

![image](/img/guide/scenemakerai-기본-ui-사용-설명서/img-04.png)

:::

| Type | What it creates | Options |
| --- | --- | --- |
| **Trailer** | A preview that condenses the plot and key appeal |   • **Prompt**: Scenes and moods you want to include (e.g., “A teaser that piques curiosity with fight scenes and tearful moments”)   • **Cut (Scene) Length*** : Seconds per scene (default 7 seconds)   • **Total Length*** : Total seconds (default 60 seconds) |
| **Main Character Short-Form** | A teaser that strings together one shot per event from the selected character’s story |   • **Prompt**: e.g., “With a scene of a bright smile”   • **Main Character***: Select a character (if multiple, they’ll be combined)   • **Cut Length*** / **Total Length*** |

:::info
💡 The list of characters and locations is automatically generated by AI analyzing the video. If the name you’re looking for isn’t listed, click **+More** or enter it manually.
:::

:::tip
🎬 **Multiple videos at once:** You can create “Compilations,” “Remixes,” or “Short-Form” videos by **selecting multiple episodes together**.
Example: From all episodes 1–10 of *Manager Kim*, “Manager Kim’s action scenes, 1 per episode”
⚠️ **You cannot select multiple baseball games at once.** Please select one game at a time.
:::

:::warning
⚠️ **What if you see “No scenes matching the criteria”?** Broaden your search query or expand the selection of source videos, then **re-compile** the playlist.
:::

