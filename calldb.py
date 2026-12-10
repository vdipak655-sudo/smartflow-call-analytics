import pandas as pd
import streamlit as st

# Page setup
st.set_page_config(page_title="Call Analytics & Data Prep", layout="wide")
st.title("📞 Call Analytics & Data Prep Dashboard")

# Upload files
file1 = st.file_uploader("Upload Inbound CSV", type="csv")
file2 = st.file_uploader("Upload Outbound CSV", type="csv")


# Helper Function 1: Handle Text Status Columns (DAX 1, 2, 3)
def create_status_column(
    df,
    column_name,
    check_direction,
    check_status=None,
    default_text="",
    match_text="Callback Done",
):
    df[column_name] = default_text

    # Set default values for Non-Missed calls
    df.loc[df["Direction"] == "Outbound", column_name] = "Outbound"
    df.loc[
        (df["Direction"] == "Inbound") & (df["Status"] == "Answered"),
        column_name,
    ] = "Answered"

    # Process Missed Inbound calls
    missed_mask = (df["Direction"] == "Inbound") & (df["Status"] == "Missed")
    missed_indices = df[missed_mask].index

    for idx in missed_indices:
        current_number = df.at[idx, "Customer10Digit"]
        current_time = df.at[idx, "Time"]

        if pd.isna(current_number) or pd.isna(current_time):
            continue

        condition = (
            (df["Customer10Digit"] == current_number)
            & (df["Time"] > current_time)
            & (df["Direction"] == check_direction)
        )

        if check_status is not None:
            condition &= df["Status"] == check_status

        if condition.any():
            df.at[idx, column_name] = match_text

    return df


# Helper Function 2: Count Reverted Calls (DAX 4)
def calculate_reverted_count(df):
    column_name = "Call Reverted Count"
    df[column_name] = pd.NA

    missed_mask = (df["Direction"] == "Inbound") & (df["Status"] == "Missed")
    missed_indices = df[missed_mask].index

    for idx in missed_indices:
        current_number = df.at[idx, "Customer10Digit"]
        current_time = df.at[idx, "Time"]

        if pd.isna(current_number) or pd.isna(current_time):
            continue

        outbound_count = (
            (df["Customer10Digit"] == current_number)
            & (df["Time"] > current_time)
            & (df["Direction"] == "Outbound")
        ).sum()

        if outbound_count > 0:
            df.at[idx, column_name] = int(outbound_count)

    df[column_name] = pd.to_numeric(df[column_name], errors="coerce").astype("Int64")
    return df


# Helper Function 3: Prevent PyArrow OverflowError & MaskedArray TypeError on st.dataframe()
def make_arrow_safe(df):
    safe_df = df.copy()
    for col in safe_df.columns:
        if pd.api.types.is_datetime64_any_dtype(safe_df[col]):
            safe_df[col] = safe_df[col].astype("object").fillna("").astype(str)
        elif not pd.api.types.is_numeric_dtype(safe_df[col]) or isinstance(
            safe_df[col].dtype, pd.core.arrays.masked.BaseMaskedDtype
        ):
            safe_df[col] = safe_df[col].astype("object").fillna("").astype(str)
    return safe_df


# Execute logic when both files are uploaded
if file1 is not None and file2 is not None:

    # 1. Read CSV files as strings first to prevent 64-bit integer overflow on long IDs/numbers
    inbound_df = pd.read_csv(file1, dtype=str)
    outbound_df = pd.read_csv(file2, dtype=str)

    # Strip accidental leading/trailing whitespace from column names
    inbound_df.columns = inbound_df.columns.str.strip()
    outbound_df.columns = outbound_df.columns.str.strip()

    # Force explicit direction tags if missing
    if "Direction" not in inbound_df.columns:
        inbound_df["Direction"] = "Inbound"
    if "Direction" not in outbound_df.columns:
        outbound_df["Direction"] = "Outbound"

    # 2. Parse Date/Time column cleanly without turning valid values into NaT
    for df in (inbound_df, outbound_df):
        if "Date" in df.columns and "Time" in df.columns:
            combined = (
                df["Date"].astype(str).str.strip()
                + " "
                + df["Time"].astype(str).str.strip()
            )
            parsed = pd.to_datetime(combined, dayfirst=True, errors="coerce")
            if parsed.isna().all():
                parsed = pd.to_datetime(combined, errors="coerce")
            df["Time"] = parsed
        elif "Date" in df.columns:
            parsed = pd.to_datetime(
                df["Date"].astype(str).str.strip(), dayfirst=True, errors="coerce"
            )
            if parsed.isna().all():
                parsed = pd.to_datetime(
                    df["Date"].astype(str).str.strip(), errors="coerce"
                )
            df["Time"] = parsed
        else:
            df["Time"] = pd.NaT

    # 4. Append Data
    appended_df = pd.concat([inbound_df, outbound_df], ignore_index=True)

    # Clean whitespace on Direction and Status so exact matches never fail
    if "Direction" in appended_df.columns:
        appended_df["Direction"] = appended_df["Direction"].astype(str).str.strip()
    if "Status" in appended_df.columns:
        appended_df["Status"] = appended_df["Status"].astype(str).str.strip()

    # 5. Clean Customer 10-Digit Number
    if "Client Number" in appended_df.columns:
        appended_df["Customer10Digit"] = (
            appended_df["Client Number"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.replace(".0", "", regex=False)
            .str[-10:]
        )
    else:
        appended_df["Customer10Digit"] = ""

    # 6. Sort DataFrame
    appended_df = appended_df.sort_values(
        ["Customer10Digit", "Time"]
    ).reset_index(drop=True)

    # 7. Apply DAX Transformations
    if "Direction" in appended_df.columns and "Status" in appended_df.columns:
        appended_df = create_status_column(
            appended_df,
            column_name="Callback Status",
            check_direction="Inbound",
            check_status="Answered",
            default_text="No answered callback from patient",
            match_text="Callback Done",
        )

        appended_df = create_status_column(
            appended_df,
            column_name="Call Reverted Status",
            check_direction="Outbound",
            check_status=None,
            default_text="Not reverted",
            match_text="Callback Done",
        )

        appended_df = create_status_column(
            appended_df,
            column_name="Call Revert Answer Status",
            check_direction="Outbound",
            check_status="Answered",
            default_text="Not Answered",
            match_text="Call Answered",
        )

        appended_df = calculate_reverted_count(appended_df)

    # ==========================================
    # DASHBOARD SECTION
    # ==========================================
    st.markdown("---")
    st.header("📊 Call Performance Summary")

    total_calls = len(appended_df)

    # Inbound Counts
    inbound_mask = appended_df["Direction"] == "Inbound"
    inbound_total = inbound_mask.sum()
    inbound_answered = (
        inbound_mask & (appended_df["Status"] == "Answered")
    ).sum()
    inbound_missed = (inbound_mask & (appended_df["Status"] == "Missed")).sum()

    # Outbound Counts
    outbound_mask = appended_df["Direction"] == "Outbound"
    outbound_total = outbound_mask.sum()
    outbound_answered = (
        outbound_mask & (appended_df["Status"] == "Answered")
    ).sum()
    outbound_missed = (
        outbound_mask & (appended_df["Status"] == "Missed")
    ).sum()

    # Calculate percentages safely
    inbound_ans_pct = (
        (inbound_answered / inbound_total * 100) if inbound_total > 0 else 0
    )
    inbound_miss_pct = (
        (inbound_missed / inbound_total * 100) if inbound_total > 0 else 0
    )

    outbound_ans_pct = (
        (outbound_answered / outbound_total * 100) if outbound_total > 0 else 0
    )
    outbound_miss_pct = (
        (outbound_missed / outbound_total * 100) if outbound_total > 0 else 0
    )

    # Row 1: High Level Metric Cards
    m1, m2, m3 = st.columns(3)
    m1.metric("Total Calls Processed", f"{total_calls:,}")
    m2.metric(
        "Total Inbound Calls",
        f"{inbound_total:,}",
        f"{inbound_total/total_calls*100:.1f}% of total"
        if total_calls > 0
        else "0%",
    )
    m3.metric(
        "Total Outbound Calls",
        f"{outbound_total:,}",
        f"{outbound_total/total_calls*100:.1f}% of total"
        if total_calls > 0
        else "0%",
    )

    st.markdown("---")

    # Row 2: Inbound vs Outbound Breakdown Columns
    col_in, col_out = st.columns(2)

    with col_in:
        st.subheader("📥 Inbound Calls Breakdown")
        ic1, ic2 = st.columns(2)
        ic1.metric(
            "Answered Calls",
            f"{inbound_answered:,}",
            f"{inbound_ans_pct:.1f}%",
        )
        ic2.metric(
            "Missed Calls",
            f"{inbound_missed:,}",
            f"-{inbound_miss_pct:.1f}%",
            delta_color="inverse",
        )

        st.caption("Answered Rate")
        st.progress(inbound_ans_pct / 100 if inbound_total > 0 else 0)

    with col_out:
        st.subheader("📤 Outbound Calls Breakdown")
        oc1, oc2 = st.columns(2)
        oc1.metric(
            "Answered Calls",
            f"{outbound_answered:,}",
            f"{outbound_ans_pct:.1f}%",
        )
        oc2.metric(
            "Unanswered / Missed",
            f"{outbound_missed:,}",
            f"-{outbound_miss_pct:.1f}%",
            delta_color="inverse",
