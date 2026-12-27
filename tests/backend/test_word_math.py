import _app_paths  # Make source modules available to standalone runs.
import unittest
import xml.etree.ElementTree as ET

from word_math import M, W, paragraph_with_math


class WordMathTests(unittest.TestCase):
    def test_summation_keeps_limits_and_nested_subscript(self):
        paragraph = ET.fromstring(f"""
            <w:p xmlns:w="{W}" xmlns:m="{M}">
                <w:r><w:t>Total: </w:t></w:r>
                <m:oMath><m:nary>
                    <m:naryPr><m:chr m:val="∑"/><m:limLoc m:val="undOvr"/></m:naryPr>
                    <m:sub><m:r><m:t>i = 1</m:t></m:r></m:sub>
                    <m:sup><m:r><m:t>4</m:t></m:r></m:sup>
                    <m:e><m:sSub>
                        <m:e><m:r><m:t>P</m:t></m:r></m:e>
                        <m:sub><m:r><m:t>i</m:t></m:r></m:sub>
                    </m:sSub></m:e>
                </m:nary></m:oMath>
            </w:p>
        """)
        self.assertEqual(paragraph_with_math(paragraph), r"Total: $\sum_{i = 1}^{4} {P}_{i}$")

    def test_integral_defaults_and_hidden_limit(self):
        paragraph = ET.fromstring(f"""
            <w:p xmlns:w="{W}" xmlns:m="{M}">
                <m:oMath><m:nary>
                    <m:naryPr><m:subHide/><m:supHide m:val="0"/></m:naryPr>
                    <m:sub><m:r><m:t>0</m:t></m:r></m:sub>
                    <m:sup><m:r><m:t>1</m:t></m:r></m:sup>
                    <m:e><m:r><m:t>x</m:t></m:r></m:e>
                </m:nary></m:oMath>
            </w:p>
        """)
        self.assertEqual(paragraph_with_math(paragraph), r"$\int^{1} x$")


if __name__ == "__main__":
    unittest.main()
