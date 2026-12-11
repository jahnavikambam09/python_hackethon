import re
from collections import Counter, defaultdict
from datetime import datetime

import emoji
import pandas as pd
import streamlit as st


# ---------- Page setup ----------
st.set_page_config(
    page_title="WhatsApp Group Chat Analyser",
    page_icon="💬",
    layout="wide",
)

st.markdown("""
<style>
.stApp {
    background: linear-gradient(135deg, #f4f8fb 0%, #edf8f4 100%);
}
.hero {
    padding: 28px;
    border-radius: 18px;
    color: white;
    background: linear-gradient(110deg, #075e54, #128c7e);
    margin-bottom: 20px;
}
.hero h1 {
    margin: 0;
    font-size: 2.2rem;
}
.hero p {
    margin-bottom: 0;
    opacity: 0.92;
}
</style>
""", unsafe_allow_html=True)


# ---------- Chat parsing ----------
# Supports common lines such as:
# 31/12/2025, 10:30 pm - Name: Message
# [31/12/25, 22:30:15] Name: Message
MESSAGE_START = re.compile(
    r"^\[?(?P<date>\d{1,4}[/-]\d{1,2}[/-]\d{1,4}),\s*"
    r"(?P<time>\d{1,2}:\d{2}(?::\d{2})?\s*"
    r"(?:[ap]\.?\s*m\.?)?)\]?\s*-?\s*(?P<body>.*)$",
    re.IGNORECASE,
)

DATE_FORMATS = [
    "%d/%m/%Y", "%d/%m/%y",
    "%m/%d/%Y", "%m/%d/%y",
    "%Y/%m/%d",
]
TIME_FORMATS = [
    "%I:%M %p", "%I:%M:%S %p",
    "%H:%M", "%H:%M:%S",
]

STOP_WORDS = {
    "a", "an", "the", "and", "or", "but", "if", "is", "it", "to",
    "of", "in", "on", "at", "for", "with", "as", "be", "by", "i",
    "you", "we", "they", "he", "she", "this", "that", "are", "was",
    "were", "do", "does", "did", "have", "has", "had", "not", "so",
    "your", "our", "their", "from", "will", "can", "just", "about",
}


def parse_timestamp(date_text, time_text):
    """Convert date and time text into a datetime value."""
    date_text = date_text.replace("-", "/")
    time_text = time_text.replace("\u202f", " ").replace("\xa0", " ")
    time_text = re.sub(r"\s+", " ", time_text.strip().upper())
    time_text = time_text.replace(".", "")

    parts = date_text.split("/")

    # Use day/month order for ambiguous dates, common in many WhatsApp exports.
    if len(parts[0]) == 4:
        date_formats = ["%Y/%m/%d"]
    elif int(parts[0]) > 12:
        date_formats = ["%d/%m/%Y", "%d/%m/%y"]
    elif int(parts[1]) > 12:
        date_formats = ["%m/%d/%Y", "%m/%d/%y"]
    else:
        date_formats = DATE_FORMATS

    for date_format in date_formats:
        for time_format in TIME_FORMATS:
            try:
                return datetime.strptime(
                    f"{date_text} {time_text}",
                    f"{date_format} {time_format}",
                )
            except ValueError:
                pass

    return None


def parse_chat(chat_text):
    """Parse message lines and attach any continuation lines."""
    messages = []

    for line in chat_text.splitlines():
        match = MESSAGE_START.match(line)

        if match:
            timestamp = parse_timestamp(match["date"], match["time"])
            body = match["body"]

            # System notifications without a sender are skipped.
            if timestamp and ": " in body:
                sender, text = body.split(": ", 1)
                messages.append({
                    "time": timestamp,
                    "sender": sender.strip(),
                    "text": text.strip(),
                })
        elif messages:
            # WhatsApp messages can continue on the next line.
            messages[-1]["text"] += "\n" + line

    return messages


# ---------- Chat analysis ----------
def analyse_messages(messages):
    sender_counts = Counter(message["sender"] for message in messages)
    hour_counts = Counter(message["time"].hour for message in messages)
    date_counts = Counter(message["time"].date() for message in messages)

    all_text = " ".join(message["text"] for message in messages)
    words = re.findall(r"[A-Za-z']+", all_text.lower())
    word_counts = Counter(
        word for word in words
        if word not in STOP_WORDS and len(word) > 1
    )

    emoji_counts = Counter()
    for message in messages:
        for item in emoji.emoji_list(message["text"]):
            emoji_counts[item["emoji"]] += 1

    # Estimate reply gaps between consecutive messages from different people.
    reply_gaps = defaultdict(list)

    for previous, current in zip(messages, messages[1:]):
        gap_seconds = (current["time"] - previous["time"]).total_seconds()

        if (
            previous["sender"] != current["sender"]
            and 0 < gap_seconds <= 24 * 60 * 60
        ):
            reply_gaps[current["sender"]].append(gap_seconds / 60)

    return {
        "sender_counts": sender_counts,
        "hour_counts": hour_counts,
        "date_counts": date_counts,
        "word_counts": word_counts,
        "emoji_counts": emoji_counts,
        "reply_gaps": reply_gaps,
    }


# ---------- Interface ----------
with st.sidebar:
    st.title("💬 Chat Analyser")
    st.write("Upload a WhatsApp chat export to explore its activity.")
    uploaded_file = st.file_uploader(
        "Choose a TXT file",
        type=["txt"],
    )
    st.caption("Supported file type: WhatsApp `.txt` export")

st.markdown("""
<div class="hero">
    <h1>WhatsApp Group Chat Analyser</h1>
    <p>Explore group activity, popular words, emojis, and estimated reply times.</p>
</div>
""", unsafe_allow_html=True)

if uploaded_file is None:
    st.info("Upload a WhatsApp `.txt` file using the sidebar to begin.")
else:
    chat_text = uploaded_file.getvalue().decode(
        "utf-8-sig",
        errors="replace",
    )
    messages = parse_chat(chat_text)

    if not messages:
        st.error(
            "No messages could be read. Check that the file is a WhatsApp "
            "text export in a supported date format."
        )
    else:
        results = analyse_messages(messages)

        sender_counts = results["sender_counts"]
        hour_counts = results["hour_counts"]
        date_counts = results["date_counts"]
        word_counts = results["word_counts"]
        emoji_counts = results["emoji_counts"]
        reply_gaps = results["reply_gaps"]

        busiest_hour = max(
            range(24),
            key=lambda hour: hour_counts.get(hour, 0),
        )
        top_person, top_person_count = sender_counts.most_common(1)[0]
        start_date = min(message["time"] for message in messages).date()
        end_date = max(message["time"] for message in messages).date()

        st.caption(f"Chat period: {start_date} to {end_date}")

        # Summary cards
        card1, card2, card3, card4 = st.columns(4)
        card1.metric("💬 Messages", f"{len(messages):,}")
        card2.metric("👥 Participants", len(sender_counts))
        card3.metric("🔥 Most active", top_person)
        card4.metric("🕒 Busiest hour", f"{busiest_hour:02d}:00")

        overview_tab, people_tab, words_tab, replies_tab = st.tabs([
            "📊 Overview",
            "👥 People",
            "🔤 Words & emojis",
            "⏱️ Reply times",
        ])

        with overview_tab:
            left, right = st.columns(2)

            with left:
                st.subheader("Messages by hour")
                hourly_df = pd.DataFrame({
                    "Hour": [f"{hour:02d}:00" for hour in range(24)],
                    "Messages": [
                        hour_counts.get(hour, 0) for hour in range(24)
                    ],
                }).set_index("Hour")
                st.bar_chart(hourly_df)

            with right:
                st.subheader("Messages by date")
                daily_df = pd.DataFrame(
                    sorted(date_counts.items()),
                    columns=["Date", "Messages"],
                ).set_index("Date")
                st.line_chart(daily_df)

        with people_tab:
            st.subheader("Messages per person")
            people_df = pd.DataFrame(
                sender_counts.most_common(),
                columns=["Person", "Messages"],
            ).set_index("Person")
            st.bar_chart(people_df)
            st.success(
                f"{top_person} sent the most messages: {top_person_count}."
            )

        with words_tab:
            left, right = st.columns(2)

            with left:
                st.subheader("Most used words")
                if word_counts:
                    words_df = pd.DataFrame(
                        word_counts.most_common(10),
                        columns=["Word", "Count"],
                    ).set_index("Word")
                    st.bar_chart(words_df)
                else:
                    st.info("No words to display.")

            with right:
                st.subheader("Most used emojis")
                if emoji_counts:
                    emojis_df = pd.DataFrame(
                        emoji_counts.most_common(10),
                        columns=["Emoji", "Count"],
                    ).set_index("Emoji")
                    st.bar_chart(emojis_df)
                else:
                    st.info("No emojis found.")

        with replies_tab:
            st.subheader("Estimated average reply gaps")
            if reply_gaps:
                reply_rows = [
                    {
                        "Person": person,
                        "Average gap (minutes)": round(
                            sum(gaps) / len(gaps), 2
                        ),
                        "Gaps counted": len(gaps),
                    }
                    for person, gaps in reply_gaps.items()
                ]
                reply_df = pd.DataFrame(reply_rows).sort_values(
                    "Average gap (minutes)"
                )
                st.dataframe(
                    reply_df,
                    hide_index=True,
                    use_container_width=True,
                )
                st.caption(
                    "These are estimates between consecutive messages from "
                    "different people, not necessarily direct replies."
                )
            else:
                st.info("Not enough messages to estimate reply times.")

        # Allow the user to save the per-person message counts.
        csv_data = pd.DataFrame(
            sender_counts.most_common(),
            columns=["Person", "Messages"],
        ).to_csv(index=False).encode("utf-8")

        st.download_button(
            "⬇️ Download message counts as CSV",
            data=csv_data,
            file_name="message_counts.csv",
            mime="text/csv",
        )